package com.fintwin;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Verifies the optional Python tool-calling service integration: the Java backend
 * forwards stored transactions to POST /ask and returns the handled reply without
 * requiring an OpenAI key.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class AiServicePythonToolsIntegrationTest {

    private static final AtomicReference<String> LAST_PYTHON_REQUEST = new AtomicReference<>();
    private static final HttpServer PYTHON_STUB = startPythonStub();

    private static HttpServer startPythonStub() {
        try {
            HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
            server.createContext("/ask", exchange -> {
                String requestBody = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                LAST_PYTHON_REQUEST.set(requestBody);
                byte[] response = """
                        {"handled":true,"answer":"Python tool answer: total income is ₹49,700 across 3 income transactions.","tool_calls":[{"tool":"get_summary"}],"usage":{"cost_usd":0.0}}
                        """.getBytes(StandardCharsets.UTF_8);
                exchange.getResponseHeaders().add("Content-Type", "application/json");
                exchange.sendResponseHeaders(200, response.length);
                exchange.getResponseBody().write(response);
                exchange.close();
            });
            server.start();
            return server;
        } catch (IOException ex) {
            throw new IllegalStateException("Could not start Python stub server", ex);
        }
    }

    @DynamicPropertySource
    static void registerProperties(DynamicPropertyRegistry registry) {
        registry.add("spring.datasource.url", () -> "jdbc:h2:mem:aipythondb;DB_CLOSE_DELAY=-1");
        registry.add("spring.datasource.driver-class-name", () -> "org.h2.Driver");
        registry.add("spring.datasource.username", () -> "sa");
        registry.add("spring.datasource.password", () -> "");
        registry.add("spring.jpa.hibernate.ddl-auto", () -> "create-drop");
        registry.add("spring.jpa.database-platform", () -> "org.hibernate.dialect.H2Dialect");
        registry.add("app.jwt.secret", () -> "TestSecretKeyForJWTTokenGenerationMustBeAtLeast256BitsLong");
        registry.add("app.jwt.expiration-ms", () -> "86400000");
        // Deliberately no OpenAI key: Python tool-calling is enough for handled questions.
        registry.add("app.ai.api-key", () -> "");
        registry.add("app.ai.python-service-url", () -> "http://127.0.0.1:" + PYTHON_STUB.getAddress().getPort());
        registry.add("app.ai.python-service-timeout-seconds", () -> "3");
    }

    @AfterAll
    static void stopPythonStub() {
        PYTHON_STUB.stop(0);
    }

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void forwardsStoredTransactionsToPythonToolServiceAndReturnsItsAnswer() throws Exception {
        String token = registerUser();
        byte[] csv = new ClassPathResource("fintwin_test_bank_statement.csv").getInputStream().readAllBytes();
        MockMultipartFile file = new MockMultipartFile("file", "fintwin_test_bank_statement.csv", "text/csv", csv);
        mockMvc.perform(multipart("/api/transactions/upload")
                        .file(file)
                        .header("Authorization", "Bearer " + token))
                .andExpect(status().isOk());

        String body = objectMapper.writeValueAsString(Map.of("question", "What is my total income?"));
        MvcResult result = mockMvc.perform(post("/api/ai/chat")
                        .header("Authorization", "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isOk())
                .andReturn();

        JsonNode data = objectMapper.readTree(result.getResponse().getContentAsString(StandardCharsets.UTF_8))
                .path("data");
        assertEquals("fintwin-python-tools", data.path("model").asText());
        assertTrue(data.path("reply").asText().contains("₹49,700"), data.path("reply").asText());

        String forwarded = LAST_PYTHON_REQUEST.get();
        assertNotNull(forwarded, "Python service should have received a request");
        JsonNode forwardedJson = objectMapper.readTree(forwarded);
        assertEquals("What is my total income?", forwardedJson.path("question").asText());
        JsonNode transactions = forwardedJson.path("transactions");
        assertEquals(30, transactions.size());
        JsonNode bigBasket = null;
        JsonNode netflix = null;
        for (JsonNode tx : transactions) {
            if ("BigBasket groceries".equals(tx.path("description").asText())) {
                bigBasket = tx;
            }
            if ("Netflix subscription".equals(tx.path("description").asText())) {
                netflix = tx;
            }
        }
        assertNotNull(bigBasket);
        assertEquals("2026-11-02", bigBasket.path("date").asText());
        assertEquals("GROCERIES", bigBasket.path("category").asText());
        assertEquals("EXPENSE", bigBasket.path("type").asText());
        assertEquals(1850.0, bigBasket.path("amount").asDouble());
        assertNotNull(netflix);
        assertTrue(netflix.path("subscription").asBoolean());
        assertEquals("SUBSCRIPTIONS", netflix.path("category").asText());
    }

    private String registerUser() throws Exception {
        String email = "ai-python-" + UUID.randomUUID() + "@example.com";
        String body = objectMapper.writeValueAsString(Map.of(
                "fullName", "AI Python Test",
                "email", email,
                "password", "Password123!"
        ));
        MvcResult result = mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated())
                .andReturn();
        return objectMapper.readTree(result.getResponse().getContentAsString())
                .path("data").path("token").asText();
    }
}
