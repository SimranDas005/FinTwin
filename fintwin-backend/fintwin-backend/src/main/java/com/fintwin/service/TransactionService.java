package com.fintwin.service;

import com.fintwin.dto.TransactionDTO;
import com.fintwin.dto.UploadResponse;
import com.fintwin.model.Transaction;
import com.fintwin.model.Transaction.TransactionCategory;
import com.fintwin.model.Transaction.TransactionType;
import com.fintwin.model.User;
import com.fintwin.repository.TransactionRepository;
import com.fintwin.repository.UserRepository;
import com.fintwin.util.TransactionCategorizationUtil;
import org.apache.commons.csv.CSVFormat;
import org.apache.commons.csv.CSVParser;
import org.apache.commons.csv.CSVRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.multipart.MultipartFile;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

/**
 * Service for parsing, storing, and retrieving bank transactions from CSV uploads.
 *
 * Supported CSV shapes:
 *  - Canonical signed format: date, description, amount
 *      negative amounts are expenses, positive amounts are income.
 *  - Unsigned legacy format: date, description, amount (all positive)
 *      income is identified from descriptions (salary, credit, refund, ...).
 *  - Bank export format: Date, Description, Category, Type, Amount_INR, Balance_INR
 *      Type (Credit/Debit) determines income vs expense; optional Category is mapped.
 *  - Separate Debit/Credit (Withdrawal/Deposit) columns are also supported.
 */
@Service
public class TransactionService {

    private static final Logger logger = LoggerFactory.getLogger(TransactionService.class);

    private static final List<DateTimeFormatter> DATE_FORMATTERS = List.of(
            DateTimeFormatter.ofPattern("yyyy-MM-dd"),
            DateTimeFormatter.ofPattern("yyyy/MM/dd"),
            DateTimeFormatter.ofPattern("yyyyMMdd"),
            DateTimeFormatter.ofPattern("dd/MM/yyyy"),
            DateTimeFormatter.ofPattern("dd-MM-yyyy"),
            DateTimeFormatter.ofPattern("dd.MM.yyyy"),
            DateTimeFormatter.ofPattern("MM/dd/yyyy"),
            DateTimeFormatter.ofPattern("MM-dd-yyyy"),
            DateTimeFormatter.ofPattern("dd-MMM-yyyy", Locale.ENGLISH),
            DateTimeFormatter.ofPattern("dd MMM yyyy", Locale.ENGLISH),
            DateTimeFormatter.ofPattern("MMM dd, yyyy", Locale.ENGLISH),
            DateTimeFormatter.ofPattern("MMM d, yyyy", Locale.ENGLISH)
    );

    private static final List<DateTimeFormatter> DATE_TIME_FORMATTERS = List.of(
            DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss"),
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss"),
            DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm"),
            DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm:ss"),
            DateTimeFormatter.ofPattern("dd-MM-yyyy HH:mm:ss")
    );

    @Autowired
    private TransactionRepository transactionRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private TransactionCategorizationUtil categorizationUtil;

    /** Resolved CSV column layout and amount convention. */
    private static final class CsvLayout {
        private final String dateHeader;
        private final String descriptionHeader;
        private final String amountHeader;
        private final String debitHeader;
        private final String creditHeader;
        private final String typeHeader;
        private final String categoryHeader;
        private final boolean signedMode;
        private final boolean debitCreditOnly;

        private CsvLayout(String dateHeader, String descriptionHeader, String amountHeader,
                          String debitHeader, String creditHeader, String typeHeader,
                          String categoryHeader, boolean signedMode) {
            this.dateHeader = dateHeader;
            this.descriptionHeader = descriptionHeader;
            this.amountHeader = amountHeader;
            this.debitHeader = debitHeader;
            this.creditHeader = creditHeader;
            this.typeHeader = typeHeader;
            this.categoryHeader = categoryHeader;
            this.signedMode = signedMode;
            this.debitCreditOnly = amountHeader == null && (debitHeader != null || creditHeader != null);
        }
    }

    /**
     * Parse and store transactions from an uploaded CSV file.
     * Existing transactions are preserved; exact duplicate rows are skipped.
     */
    @Transactional
    public UploadResponse uploadTransactions(String userEmail, MultipartFile file) {
        if (file.isEmpty()) {
            throw new IllegalArgumentException("CSV file is empty");
        }

        String fileName = file.getOriginalFilename();
        if (fileName == null || !fileName.toLowerCase(Locale.ROOT).endsWith(".csv")) {
            throw new IllegalArgumentException("Only CSV files are accepted");
        }

        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found: " + userEmail));

        List<Transaction> parsedTransactions = new ArrayList<>();
        List<Transaction> savedTransactions = new ArrayList<>();
        List<String> errors = new ArrayList<>();
        int skippedDuplicates = 0;
        int totalRows = 0;

        Set<String> existingFingerprints = new HashSet<>();
        for (Transaction existing : transactionRepository.findByUserIdOrderByTransactionDateDesc(user.getId())) {
            existingFingerprints.add(fingerprint(existing));
        }

        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(file.getInputStream(), StandardCharsets.UTF_8));
             CSVParser csvParser = new CSVParser(reader, CSVFormat.DEFAULT.builder()
                     .setHeader()
                     .setSkipHeaderRecord(true)
                     .setIgnoreHeaderCase(true)
                     .setIgnoreEmptyLines(true)
                     .setTrim(true)
                     .build())) {

            Map<String, String> headers = new HashMap<>();
            for (String header : csvParser.getHeaderMap().keySet()) {
                headers.put(normalizeHeader(header), header);
            }

            String dateHeader = pickHeader(headers,
                    "date", "transaction_date", "txn_date", "trans_date", "value_date",
                    "posting_date", "transactiondate");
            String descriptionHeader = pickHeader(headers,
                    "description", "narration", "particulars", "details", "merchant",
                    "merchant_name", "transaction_description", "remarks", "memo", "name");
            String amountHeader = pickHeader(headers,
                    "amount", "amount_inr", "transaction_amount", "value", "amt",
                    "amount_rs", "amount_in_rs", "amount_inr");
            String debitHeader = pickHeader(headers,
                    "debit", "debit_amount", "withdrawal", "withdrawal_amount",
                    "withdrawal_amt", "dr");
            String creditHeader = pickHeader(headers,
                    "credit", "credit_amount", "deposit", "deposit_amount",
                    "deposit_amt", "cr");
            String typeHeader = pickHeader(headers,
                    "type", "transaction_type", "txn_type", "dr_cr", "debit_credit",
                    "direction", "flow", "credit_debit");
            String categoryHeader = pickHeader(headers,
                    "category", "transaction_category", "merchant_category", "cat");

            if (dateHeader == null || descriptionHeader == null) {
                throw new IllegalArgumentException(
                        "Missing required columns. Expected a date column and a description column.");
            }
            if (amountHeader == null && debitHeader == null && creditHeader == null) {
                throw new IllegalArgumentException(
                        "Missing amount column. Expected columns such as: date, description, amount "
                                + "or debit/credit (withdrawal/deposit) columns.");
            }

            List<CSVRecord> records = csvParser.getRecords();
            totalRows = records.size();

            // Determine whether the file uses signed amounts (negative = expense).
            boolean signedMode = false;
            if (typeHeader == null) {
                for (CSVRecord record : records) {
                    try {
                        BigDecimal raw = readRawAmount(record, amountHeader, debitHeader, creditHeader);
                        if (raw.signum() < 0) {
                            signedMode = true;
                            break;
                        }
                    } catch (RuntimeException ignored) {
                        // Row-level amount errors are reported during the main parsing pass.
                    }
                }
            }

            CsvLayout layout = new CsvLayout(dateHeader, descriptionHeader, amountHeader,
                    debitHeader, creditHeader, typeHeader, categoryHeader, signedMode);

            int rowNumber = 0;
            for (CSVRecord record : records) {
                rowNumber++;
                try {
                    Transaction transaction = parseRecord(record, user, layout);
                    String key = fingerprint(transaction);
                    if (!existingFingerprints.add(key)) {
                        skippedDuplicates++;
                        continue;
                    }
                    parsedTransactions.add(transaction);
                } catch (Exception e) {
                    String errorMsg = "Row " + rowNumber + ": " + e.getMessage();
                    errors.add(errorMsg);
                    logger.warn("CSV parse error — {}", errorMsg);
                }
            }
        } catch (IllegalArgumentException e) {
            throw e;
        } catch (Exception e) {
            throw new RuntimeException("Failed to parse CSV file: " + e.getMessage(), e);
        }

        if (!parsedTransactions.isEmpty()) {
            savedTransactions = transactionRepository.saveAll(parsedTransactions);
        }

        String message = String.format(
                "Processed %d rows. %d saved, %d duplicates skipped, %d failed.",
                totalRows, savedTransactions.size(), skippedDuplicates, errors.size());
        logger.info("CSV upload complete for user {}: {}", userEmail, message);

        return UploadResponse.builder()
                .totalRows(totalRows)
                .parsedSuccessfully(savedTransactions.size())
                .skippedDuplicates(skippedDuplicates)
                .failedRows(errors.size())
                .message(message)
                .transactions(savedTransactions.stream().map(this::toDTO).toList())
                .errors(errors)
                .build();
    }

    private Transaction parseRecord(CSVRecord record, User user, CsvLayout layout) {
        String dateStr = getCell(record, layout.dateHeader);
        String description = getCell(record, layout.descriptionHeader);

        if (dateStr.isEmpty() || description.isEmpty()) {
            throw new IllegalArgumentException("Date and description are required");
        }

        LocalDate date = parseDate(dateStr);
        BigDecimal rawAmount = readRawAmount(record, layout.amountHeader, layout.debitHeader, layout.creditHeader);
        if (rawAmount.signum() == 0) {
            throw new IllegalArgumentException("Amount cannot be zero");
        }

        String typeStr = getCell(record, layout.typeHeader);
        TransactionType explicitType = parseType(typeStr);
        TransactionType type;
        if (explicitType != null) {
            type = explicitType;
        } else if (layout.signedMode || layout.debitCreditOnly) {
            type = rawAmount.signum() < 0 ? TransactionType.EXPENSE : TransactionType.INCOME;
        } else if (rawAmount.signum() < 0) {
            type = TransactionType.EXPENSE;
        } else {
            type = categorizationUtil.isIncomeLike(description)
                    ? TransactionType.INCOME
                    : TransactionType.EXPENSE;
        }

        BigDecimal amount = rawAmount.abs();
        String normalized = categorizationUtil.normalize(description);

        TransactionCategory providedCategory =
                categorizationUtil.mapCategoryLabel(getCell(record, layout.categoryHeader));

        TransactionCategory category;
        if (type == TransactionType.INCOME) {
            category = TransactionCategory.INCOME;
        } else if (providedCategory != null && providedCategory != TransactionCategory.INCOME) {
            category = providedCategory;
        } else {
            category = categorizationUtil.categorize(description);
        }

        boolean isSubscription = type == TransactionType.EXPENSE
                && (category == TransactionCategory.SUBSCRIPTIONS
                || categorizationUtil.isSubscription(description));
        if (isSubscription) {
            category = TransactionCategory.SUBSCRIPTIONS;
        }

        return Transaction.builder()
                .user(user)
                .transactionDate(date)
                .description(description)
                .normalizedDescription(normalized)
                .amount(amount)
                .transactionType(type)
                .category(category)
                .isSubscription(isSubscription)
                .build();
    }

    private BigDecimal readRawAmount(CSVRecord record, String amountHeader,
                                     String debitHeader, String creditHeader) {
        String amountValue = getCell(record, amountHeader);
        if (!amountValue.isEmpty()) {
            return parseAmount(amountValue);
        }

        String debitValue = getCell(record, debitHeader);
        if (!debitValue.isEmpty()) {
            return parseAmount(debitValue).abs().negate();
        }

        String creditValue = getCell(record, creditHeader);
        if (!creditValue.isEmpty()) {
            return parseAmount(creditValue).abs();
        }

        throw new IllegalArgumentException("Amount is empty");
    }

    private TransactionType parseType(String value) {
        if (value == null) return null;
        String normalized = value.trim().toLowerCase(Locale.ROOT);
        if (normalized.isEmpty()) return null;

        if (normalized.equals("cr") || normalized.equals("c") || normalized.equals("+")
                || normalized.contains("credit") || normalized.contains("income")
                || normalized.contains("deposit") || normalized.contains("inflow")) {
            return TransactionType.INCOME;
        }
        if (normalized.equals("dr") || normalized.equals("d") || normalized.equals("-")
                || normalized.contains("debit") || normalized.contains("expense")
                || normalized.contains("withdrawal") || normalized.contains("outflow")
                || normalized.contains("spend")) {
            return TransactionType.EXPENSE;
        }
        return null;
    }

    private String getCell(CSVRecord record, String header) {
        if (header == null) return "";
        String value = record.get(header);
        return value == null ? "" : value.trim();
    }

    private String normalizeHeader(String header) {
        if (header == null) return "";
        return header.replace("\uFEFF", "")
                .toLowerCase(Locale.ROOT)
                .trim()
                .replaceAll("[^a-z0-9]+", "_")
                .replaceAll("^_+|_+$", "");
    }

    private String pickHeader(Map<String, String> headers, String... aliases) {
        for (String alias : aliases) {
            String header = headers.get(alias);
            if (header != null) {
                return header;
            }
        }
        return null;
    }

    private LocalDate parseDate(String rawDateStr) {
        String dateStr = rawDateStr.trim().replaceAll("^\"|\"$", "");
        for (DateTimeFormatter formatter : DATE_FORMATTERS) {
            try {
                return LocalDate.parse(dateStr, formatter);
            } catch (DateTimeParseException ignored) {
            }
        }
        for (DateTimeFormatter formatter : DATE_TIME_FORMATTERS) {
            try {
                return LocalDateTime.parse(dateStr, formatter).toLocalDate();
            } catch (DateTimeParseException ignored) {
            }
        }
        throw new IllegalArgumentException("Cannot parse date: '" + rawDateStr + "'");
    }

    private BigDecimal parseAmount(String rawAmountStr) {
        String s = rawAmountStr.trim();
        boolean parenthesizedNegative = s.startsWith("(") && s.endsWith(")");
        if (parenthesizedNegative) {
            s = s.substring(1, s.length() - 1).trim();
        }
        // Strip currency tokens/symbols and thousands separators.
        s = s.replaceAll("(?i)(inr|usd|rs\\.?|rupees?)", "");
        s = s.replaceAll("[₹$€£,\\s]", "");
        s = s.replaceAll("[^0-9.\\-+]", "");

        if (s.isEmpty() || s.equals("-") || s.equals("+") || s.equals(".")) {
            throw new IllegalArgumentException("Cannot parse amount: '" + rawAmountStr + "'");
        }

        try {
            BigDecimal amount = new BigDecimal(s);
            return parenthesizedNegative ? amount.negate() : amount;
        } catch (NumberFormatException e) {
            throw new IllegalArgumentException("Cannot parse amount: '" + rawAmountStr + "'");
        }
    }

    private String fingerprint(Transaction transaction) {
        BigDecimal normalizedAmount = transaction.getAmount() == null
                ? BigDecimal.ZERO
                : transaction.getAmount().abs().stripTrailingZeros();
        String normalizedDescription = transaction.getNormalizedDescription() == null
                ? categorizationUtil.normalize(transaction.getDescription())
                : transaction.getNormalizedDescription();
        TransactionType type = transaction.getTransactionType() == null
                ? TransactionType.EXPENSE
                : transaction.getTransactionType();
        return transaction.getTransactionDate() + "|" + normalizedDescription + "|"
                + normalizedAmount.toPlainString() + "|" + type.name();
    }

    /**
     * Get all transactions for a user.
     */
    public List<TransactionDTO> getUserTransactions(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));
        return transactionRepository.findByUserIdOrderByTransactionDateDesc(user.getId())
                .stream().map(this::toDTO).toList();
    }

    public TransactionDTO toDTO(Transaction t) {
        return TransactionDTO.builder()
                .id(t.getId())
                .transactionDate(t.getTransactionDate())
                .description(t.getDescription())
                .normalizedDescription(t.getNormalizedDescription())
                .amount(t.getAmount())
                .transactionType(t.getTransactionType())
                .category(t.getCategory())
                .subscription(t.isSubscription())
                .build();
    }
}
