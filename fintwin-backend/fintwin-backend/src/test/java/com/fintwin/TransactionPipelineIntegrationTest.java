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

import java.math.BigDecimal;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * End-to-end backend pipeline tests: CSV upload -> transaction storage ->
 * categorization/subscriptions -> dashboard analytics -> duplicate handling.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
@TestPropertySource(properties = {
        "spring.datasource.url=jdbc:h2:mem:pipelinetestdb;DB_CLOSE_DELAY=-1",
        "spring.datasource.driver-class-name=org.h2.Driver",
        "spring.datasource.username=sa",
        "spring.datasource.password=",
        "spring.jpa.hibernate.ddl-auto=create-drop",
        "spring.jpa.database-platform=org.hibernate.dialect.H2Dialect",
        "app.jwt.secret=TestSecretKeyForJWTTokenGenerationMustBeAtLeast256BitsLong",
        "app.jwt.expiration-ms=86400000",
        "app.ai.api-key="
})
class TransactionPipelineIntegrationTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private ObjectMapper objectMapper;

    @Test
    void signedThirtyTransactionStatementProcessesFullyAndDeduplicates() throws Exception {
        String token = registerUser();

        JsonNode upload = uploadCsv(token, "fintwin_test_bank_statement.csv");
        assertEquals(30, upload.path("totalRows").asInt());
        assertEquals(30, upload.path("parsedSuccessfully").asInt());
        assertEquals(0, upload.path("skippedDuplicates").asInt());
        assertEquals(0, upload.path("failedRows").asInt());
        assertEquals(30, upload.path("transactions").size());

        JsonNode transactions = getData(get("/api/transactions"), token);
        assertEquals(30, transactions.size());

        Map<String, Integer> categoryCounts = new HashMap<>();
        int incomeCount = 0;
        int expenseCount = 0;
        for (JsonNode tx : transactions) {
            String type = tx.path("transactionType").asText();
            if ("INCOME".equals(type)) {
                incomeCount++;
                assertEquals("INCOME", tx.path("category").asText());
                assertFalse(tx.path("subscription").asBoolean());
            } else {
                assertEquals("EXPENSE", type);
                expenseCount++;
            }
            categoryCounts.merge(tx.path("category").asText(), 1, Integer::sum);
        }
        assertEquals(3, incomeCount);
        assertEquals(27, expenseCount);

        Map<String, Integer> expectedCategoryCounts = Map.ofEntries(
                Map.entry("INCOME", 3),
                Map.entry("GROCERIES", 3),
                Map.entry("FOOD_DINING", 5),
                Map.entry("SHOPPING", 2),
                Map.entry("TRANSPORT", 4),
                Map.entry("RENT", 1),
                Map.entry("UTILITIES", 3),
                Map.entry("HEALTHCARE", 2),
                Map.entry("ENTERTAINMENT", 2),
                Map.entry("EDUCATION", 2),
                Map.entry("SUBSCRIPTIONS", 2),
                Map.entry("FITNESS", 1)
        );
        assertEquals(expectedCategoryCounts, categoryCounts);
        assertFalse(categoryCounts.containsKey("MISCELLANEOUS"));

        JsonNode overview = getData(get("/api/dashboard/overview"), token);
        assertDecimal("49700", overview.path("totalIncome"));
        assertDecimal("39060", overview.path("totalExpenses"));
        assertDecimal("39060", overview.path("monthlySpending"));
        assertDecimal("10640", overview.path("savings"));
        assertDecimal("798", overview.path("totalSubscriptionSpending"));
        assertDecimal("0", overview.path("subscriptionWaste"));
        assertEquals(30, overview.path("transactionCount").asInt());
        assertEquals("0.2141", overview.path("savingsRatio").decimalValue().toPlainString());

        JsonNode categories = overview.path("categoryBreakdown");
        assertDecimal("5865", categories.path("GROCERIES"));
        assertDecimal("3220", categories.path("FOOD_DINING"));
        assertDecimal("5499", categories.path("SHOPPING"));
        assertDecimal("2855", categories.path("TRANSPORT"));
        assertDecimal("12000", categories.path("RENT"));
        assertDecimal("2429", categories.path("UTILITIES"));
        assertDecimal("705", categories.path("HEALTHCARE"));
        assertDecimal("2100", categories.path("ENTERTAINMENT"));
        assertDecimal("2389", categories.path("EDUCATION"));
        assertDecimal("798", categories.path("SUBSCRIPTIONS"));
        assertDecimal("1200", categories.path("FITNESS"));
        assertFalse(categories.has("INCOME"));
        assertFalse(categories.has("MISCELLANEOUS"));

        JsonNode subscriptions = overview.path("subscriptions");
        assertEquals(2, subscriptions.size());
        Map<String, String> subscriptionAmounts = new HashMap<>();
        for (JsonNode sub : subscriptions) {
            subscriptionAmounts.put(sub.path("serviceName").asText(), sub.path("monthlyAmount").decimalValue().toPlainString());
        }
        assertEquals(Map.of("Netflix", "649.0", "YouTube Premium", "149.0"), subscriptionAmounts);

        JsonNode trend = overview.path("spendingTrend");
        assertEquals(27, trend.size());
        assertDecimal("1850", trend.path("2026-11-02"));
        assertDecimal("12000", trend.path("2026-11-30"));
        assertTrue(trend.path("2026-11-01").isMissingNode());

        // Uploading the same file again must skip duplicates and leave analytics unchanged.
        JsonNode duplicateUpload = uploadCsv(token, "fintwin_test_bank_statement.csv");
        assertEquals(30, duplicateUpload.path("totalRows").asInt());
        assertEquals(0, duplicateUpload.path("parsedSuccessfully").asInt());
        assertEquals(30, duplicateUpload.path("skippedDuplicates").asInt());
        assertEquals(0, duplicateUpload.path("failedRows").asInt());

        assertEquals(30, getData(get("/api/transactions"), token).size());
        JsonNode overviewAfterDuplicate = getData(get("/api/dashboard/overview"), token);
        assertDecimal("49700", overviewAfterDuplicate.path("totalIncome"));
        assertDecimal("39060", overviewAfterDuplicate.path("totalExpenses"));
        assertDecimal("10640", overviewAfterDuplicate.path("savings"));
        assertDecimal("798", overviewAfterDuplicate.path("totalSubscriptionSpending"));
        assertDecimal("0", overviewAfterDuplicate.path("subscriptionWaste"));
    }

    @Test
    void duplicateSameMonthSubscriptionChargesBecomeConfirmedWasteNotTotalSpending() throws Exception {
        String token = registerUser();
        String csv = """
                date,description,amount
                2026-11-01,Monthly salary,50000.0
                2026-11-04,Netflix subscription,-649.0
                2026-11-05,Spotify subscription,-119.0
                2026-11-20,Netflix subscription,-649.0
                """;
        MockMultipartFile file = new MockMultipartFile("file", "duplicate-subs.csv", "text/csv",
                csv.getBytes(java.nio.charset.StandardCharsets.UTF_8));
        mockMvc.perform(multipart("/api/transactions/upload")
                        .file(file)
                        .header("Authorization", "Bearer " + token))
                .andExpect(status().isOk());

        JsonNode overview = getData(get("/api/dashboard/overview"), token);
        // Netflix averages 649/month and Spotify 119/month; the extra Netflix charge is confirmed waste.
        assertDecimal("768", overview.path("totalSubscriptionSpending"));
        assertDecimal("649", overview.path("subscriptionWaste"));
    }

    @Test
    void enrichedBankStatementWithCategoryTypeAndAmountInrColumnsProcesses() throws Exception {
        String token = registerUser();

        JsonNode upload = uploadCsv(token, "bank_statement_nov_2026.csv");
        assertEquals(30, upload.path("totalRows").asInt());
        assertEquals(30, upload.path("parsedSuccessfully").asInt());
        assertEquals(0, upload.path("failedRows").asInt());

        JsonNode transactions = getData(get("/api/transactions"), token);
        assertEquals(30, transactions.size());

        Map<String, Integer> categoryCounts = new HashMap<>();
        for (JsonNode tx : transactions) {
            categoryCounts.merge(tx.path("category").asText(), 1, Integer::sum);
        }
        assertEquals(3, categoryCounts.get("INCOME"));
        assertEquals(3, categoryCounts.get("GROCERIES"));
        assertEquals(5, categoryCounts.get("FOOD_DINING"));
        assertEquals(2, categoryCounts.get("SHOPPING"));
        assertEquals(4, categoryCounts.get("TRANSPORT"));
        assertEquals(1, categoryCounts.get("RENT"));
        assertEquals(3, categoryCounts.get("UTILITIES"));
        assertEquals(2, categoryCounts.get("HEALTHCARE"));
        assertEquals(2, categoryCounts.get("ENTERTAINMENT"));
        assertEquals(2, categoryCounts.get("EDUCATION"));
        assertEquals(2, categoryCounts.get("SUBSCRIPTIONS"));
        assertEquals(1, categoryCounts.get("FITNESS"));
        assertFalse(categoryCounts.containsKey("MISCELLANEOUS"));

        JsonNode overview = getData(get("/api/dashboard/overview"), token);
        assertDecimal("49700", overview.path("totalIncome"));
        assertDecimal("39060", overview.path("totalExpenses"));
        assertDecimal("10640", overview.path("savings"));
        assertDecimal("798", overview.path("totalSubscriptionSpending"));
        assertDecimal("0", overview.path("subscriptionWaste"));
        assertEquals(30, overview.path("transactionCount").asInt());
        assertEquals(27, overview.path("spendingTrend").size());
        assertEquals(2, overview.path("subscriptions").size());
    }

    private String registerUser() throws Exception {
        String email = "pipeline-" + UUID.randomUUID() + "@example.com";
        String body = objectMapper.writeValueAsString(Map.of(
                "fullName", "Pipeline Test",
                "email", email,
                "password", "Password123!"
        ));
        MvcResult result = mockMvc.perform(post("/api/auth/register")
                        .contentType(MediaType.APPLICATION_JSON)
                        .content(body))
                .andExpect(status().isCreated())
                .andReturn();
        JsonNode root = objectMapper.readTree(result.getResponse().getContentAsString());
        return root.path("data").path("token").asText();
    }

    private JsonNode uploadCsv(String token, String resourceName) throws Exception {
        byte[] content = new ClassPathResource(resourceName).getInputStream().readAllBytes();
        MockMultipartFile file = new MockMultipartFile("file", resourceName, "text/csv", content);
        MvcResult result = mockMvc.perform(multipart("/api/transactions/upload")
                        .file(file)
                        .header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andReturn();
        return objectMapper.readTree(result.getResponse().getContentAsString()).path("data");
    }

    private JsonNode getData(org.springframework.test.web.servlet.request.MockHttpServletRequestBuilder request,
                             String token) throws Exception {
        MvcResult result = mockMvc.perform(request.header("Authorization", "Bearer " + token))
                .andExpect(status().isOk())
                .andReturn();
        return objectMapper.readTree(result.getResponse().getContentAsString()).path("data");
    }

    private void assertDecimal(String expected, JsonNode actualNode) {
        BigDecimal actual = actualNode.decimalValue();
        assertEquals(0, new BigDecimal(expected).compareTo(actual),
                "Expected " + expected + " but was " + actual);
    }
}
