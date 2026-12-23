package com.fintwin;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.io.ClassPathResource;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.MvcResult;

import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * Verifies that the AI coach still answers from real stored transactions when
 * the configured LLM provider is unreachable (simulating a 429/outage).
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:aifallbackdb;DB_CLOSE_DELAY=-1",
        "spring.datasource.driver-class-name=org.h2.Driver",
        "spring.datasource.username=sa",
        "spring.datasource.password=",
        "spring.jpa.hibernate.ddl-auto=create-drop",
        "spring.jpa.database-platform=org.hibernate.dialect.H2Dialect",
        "app.jwt.secret=TestSecretKeyForJWTTokenGenerationMustBeAtLeast256BitsLong",
        "app.jwt.expiration-ms=86400000",
        "app.ai.api-key=sk-test-fallback-key",
        "app.ai.base-url=http://127.0.0.1:9/v1",
        "app.ai.timeout-seconds=1"
})
class AiFallbackIntegrationTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void providerFailureReturnsDataGroundedFallbackFromStoredTransactions() throws Exception {
        String token = registerUser();

        byte[] csv = new ClassPathResource("fintwin_test_bank_statement.csv").getInputStream().readAllBytes();
        MockMultipartFile file = new MockMultipartFile("file", "fintwin_test_bank_statement.csv", "text/csv", csv);
        mockMvc.perform(multipart("/api/transactions/upload")
                        .file(file)
                        .header("Authorization", "Bearer " + token))
                .andExpect(status().isOk());

        JsonNode summaryReply = ask(token, "Where did my money go this month?");
        // Provider is unreachable, so the backend must use the stored-data fallback.
        assertTrue(summaryReply.path("model").asText().equals("fintwin-fallback"));
        String summary = summaryReply.path("reply").asText();
        assertTrue(summary.contains("₹49,700"), summary);
        assertTrue(summary.contains("₹39,060"), summary);
        assertTrue(summary.contains("₹10,640"), summary);
        assertTrue(summary.contains("Rent ₹12,000"), summary);
        assertTrue(summary.contains("Food & Dining ₹3,220"), summary);

        JsonNode merchantReply = ask(token, "How much did I spend on BigBasket?");
        String merchant = merchantReply.path("reply").asText();
        assertTrue(merchant.contains("2026-11-02"), merchant);
        assertTrue(merchant.contains("BigBasket groceries"), merchant);
        assertTrue(merchant.contains("₹1,850"), merchant);
    }

    private JsonNode ask(String token, String question) throws Exception {
        String body = objectMapper.writeValueAsString(Map.of("question", question));
        MvcResult result = mockMvc.perform(post("/api/ai/chat")
                        .header("Authorization", "Bearer " + token)
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isOk())
                .andReturn();
        return objectMapper.readTree(result.getResponse().getContentAsString(StandardCharsets.UTF_8)).path("data");
    }

    private String registerUser() throws Exception {
        String email = "ai-fallback-" + UUID.randomUUID() + "@example.com";
        String body = objectMapper.writeValueAsString(Map.of(
                "fullName", "AI Fallback Test",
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
