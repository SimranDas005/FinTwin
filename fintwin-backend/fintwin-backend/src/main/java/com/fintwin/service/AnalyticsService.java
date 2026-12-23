package com.fintwin.service;

import com.fintwin.model.AnalyticsResult;
import com.fintwin.model.Transaction;
import com.fintwin.model.Transaction.TransactionType;
import com.fintwin.model.User;
import com.fintwin.repository.AnalyticsResultRepository;
import com.fintwin.repository.TransactionRepository;
import com.fintwin.repository.UserRepository;
import com.fintwin.util.TransactionCategorizationUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.*;
import java.util.stream.Collectors;

/**
 * Core analytics engine for FinTwin.
 *
 * Computes:
 *  - Financial Habit Score (0–100)
 *  - Alternative Credit Score (300–900)
 *  - Subscription waste
 *  - Category breakdowns
 *
 * All figures are derived from the user's stored transactions
 * (signed expense/income classification, no assumed income constant).
 */
@Service
public class AnalyticsService {

    private static final Logger logger = LoggerFactory.getLogger(AnalyticsService.class);

    @Autowired
    private AnalyticsResultRepository analyticsResultRepository;

    @Autowired
    private TransactionRepository transactionRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private SubscriptionService subscriptionService;

    @Autowired
    private TransactionCategorizationUtil categorizationUtil;

    /**
     * Compute and persist all analytics for a user.
     * Called after transaction upload.
     */
    @Transactional
    public AnalyticsResult computeAndSave(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));

        List<Transaction> transactions = transactionRepository
                .findByUserIdOrderByTransactionDateDesc(user.getId());

        if (transactions.isEmpty()) {
            throw new IllegalStateException("No transactions found. Please upload a CSV first.");
        }

        List<Transaction> incomeTransactions = transactions.stream()
                .filter(this::isIncome)
                .toList();
        List<Transaction> spendingTransactions = transactions.stream()
                .filter(t -> !isIncome(t))
                .toList();

        BigDecimal totalIncome = sumAmounts(incomeTransactions);
        BigDecimal totalSpending = sumAmounts(spendingTransactions);

        BigDecimal totalSubscriptionSpending =
                subscriptionService.getTotalSubscriptionSpending(user.getId());
        BigDecimal subscriptionWaste = subscriptionService.getTotalSubscriptionWaste(user.getId());

        BigDecimal savingsRatio = computeSavingsRatio(totalIncome, totalSpending);
        BigDecimal spendingStability = computeSpendingStability(spendingTransactions);

        // Recurring subscription cost is a budget obligation; only duplicate
        // same-month charges count as confirmed waste.
        int habitScore = computeHabitScore(savingsRatio, spendingStability,
                totalSubscriptionSpending, totalSpending);
        int creditScore = computeCreditScore(habitScore, savingsRatio, spendingTransactions.size(),
                totalSpending, totalIncome);

        // Delete old result and insert fresh
        analyticsResultRepository.deleteByUserId(user.getId());

        AnalyticsResult result = AnalyticsResult.builder()
                .user(user)
                .financialHabitScore(habitScore)
                .creditScore(creditScore)
                .totalSubscriptionSpending(totalSubscriptionSpending)
                .subscriptionWaste(subscriptionWaste)
                .monthlySpending(totalSpending)
                .totalIncome(totalIncome)
                .savingsRatio(savingsRatio)
                .spendingStability(spendingStability)
                .build();

        AnalyticsResult saved = analyticsResultRepository.save(result);
        logger.info("Analytics computed for {}: income={}, expenses={}, habit={}, credit={}",
                userEmail, totalIncome, totalSpending, habitScore, creditScore);
        return saved;
    }

    /**
     * Get (or compute) the latest analytics result for a user.
     */
    public AnalyticsResult getOrCompute(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));

        return analyticsResultRepository.findTopByUserIdOrderByComputedAtDesc(user.getId())
                .orElseGet(() -> computeAndSave(userEmail));
    }

    /**
     * Explicit transaction type wins. Legacy rows without a type fall back to
     * description-based income detection.
     */
    private boolean isIncome(Transaction transaction) {
        TransactionType type = transaction.getTransactionType();
        if (type != null) {
            return type == TransactionType.INCOME;
        }
        return categorizationUtil.isIncomeLike(transaction.getDescription());
    }

    private BigDecimal sumAmounts(List<Transaction> transactions) {
        return transactions.stream()
                .map(t -> t.getAmount() == null ? BigDecimal.ZERO : t.getAmount().abs())
                .reduce(BigDecimal.ZERO, BigDecimal::add);
    }

    /**
     * Financial Habit Score: 0–100
     *
     * Components:
     *  - Savings ratio:         40 points (the more you save, the better)
     *  - Spending stability:    30 points (consistent spending patterns are healthy)
     *  - Recurring subscription burden: 20 points (total subscription obligations
     *                            relative to spending; this is burden, not waste)
     *  - Transaction activity:  10 points (regular transactions show financial activity)
     */
    private int computeHabitScore(BigDecimal savingsRatio,
                                   BigDecimal spendingStability,
                                   BigDecimal totalSubscriptionSpending,
                                   BigDecimal totalSpending) {
        double savings = savingsRatio.doubleValue();        // 0.0–1.0
        double stability = spendingStability.doubleValue(); // 0.0–1.0

        // Savings component: max 40 pts
        double savingsScore = Math.min(savings * 1.5, 1.0) * 40.0;

        // Stability component: max 30 pts
        double stabilityScore = stability * 30.0;

        // Recurring subscription burden: max 20 pts (penalise high recurring
        // obligations share, without assuming all subscriptions are wasteful)
        double subRatio = 0.0;
        if (totalSpending.compareTo(BigDecimal.ZERO) > 0) {
            subRatio = totalSubscriptionSpending.doubleValue() / totalSpending.doubleValue();
        }
        double subScore = Math.max(0.0, (1.0 - subRatio * 3.0)) * 20.0;

        // Activity: always 10 pts (has transactions)
        double activityScore = 10.0;

        int score = (int) Math.round(savingsScore + stabilityScore + subScore + activityScore);
        return Math.min(100, Math.max(0, score));
    }

    /**
     * Alternative Credit Score: 300–900
     *
     * Based on behavioral financial analysis:
     *  - Financial habit score is the primary driver (maps 0–100 → 300–900)
     *  - Modulated by savings ratio, transaction count and actual spending/income ratio
     */
    private int computeCreditScore(int habitScore,
                                    BigDecimal savingsRatio,
                                    int transactionCount,
                                    BigDecimal totalSpending,
                                    BigDecimal totalIncome) {
        // Base: map habit score from 0–100 to 300–900 range
        double base = 300.0 + (habitScore / 100.0) * 600.0;

        // Savings bonus: up to +60 pts for high savings
        double savingsBonus = savingsRatio.doubleValue() * 60.0;

        // Transaction activity bonus: up to +30 pts
        double activityBonus = Math.min(transactionCount / 50.0, 1.0) * 30.0;

        // High spending penalty: if spending > 80% of actual income, penalise
        double spendRatio;
        if (totalIncome.compareTo(BigDecimal.ZERO) > 0) {
            spendRatio = totalSpending.doubleValue() / totalIncome.doubleValue();
        } else {
            spendRatio = totalSpending.compareTo(BigDecimal.ZERO) > 0 ? 1.0 : 0.0;
        }
        double spendingPenalty = spendRatio > 0.8 ? (spendRatio - 0.8) * 100.0 : 0.0;

        int score = (int) Math.round(base + savingsBonus + activityBonus - spendingPenalty);
        return Math.min(900, Math.max(300, score));
    }

    /**
     * Savings ratio = (actual income - total spending) / actual income
     * Capped between 0.0 and 1.0. Returns 0 when no income was recorded.
     */
    private BigDecimal computeSavingsRatio(BigDecimal totalIncome, BigDecimal totalSpending) {
        if (totalIncome.compareTo(BigDecimal.ZERO) <= 0) return BigDecimal.ZERO;
        BigDecimal saved = totalIncome.subtract(totalSpending);
        if (saved.compareTo(BigDecimal.ZERO) <= 0) return BigDecimal.ZERO;
        BigDecimal ratio = saved.divide(totalIncome, 4, RoundingMode.HALF_UP);
        return ratio.min(BigDecimal.ONE);
    }

    /**
     * Spending stability = inverse of coefficient of variation across daily spending.
     * High stability (low CV) → score near 1.0.
     * Erratic spending → score near 0.0.
     */
    private BigDecimal computeSpendingStability(List<Transaction> transactions) {
        if (transactions.size() < 2) return new BigDecimal("0.5");

        // Group by date and sum
        Map<String, BigDecimal> dailySpending = transactions.stream()
                .collect(Collectors.groupingBy(
                        t -> t.getTransactionDate().toString(),
                        Collectors.reducing(BigDecimal.ZERO, t -> t.getAmount().abs(), BigDecimal::add)
                ));

        List<Double> amounts = dailySpending.values().stream()
                .map(BigDecimal::doubleValue)
                .collect(Collectors.toList());

        double mean = amounts.stream().mapToDouble(d -> d).average().orElse(0.0);
        if (mean == 0.0) return new BigDecimal("0.5");

        double variance = amounts.stream()
                .mapToDouble(d -> Math.pow(d - mean, 2))
                .average()
                .orElse(0.0);

        double stdDev = Math.sqrt(variance);
        double cv = stdDev / mean; // Coefficient of Variation

        // Invert and normalise: CV=0 → stability=1.0, CV=2 → stability≈0
        double stability = Math.max(0.0, 1.0 - (cv / 2.0));
        return BigDecimal.valueOf(stability).setScale(4, RoundingMode.HALF_UP);
    }

    /**
     * Get spending breakdown by category for a user.
     * Income rows are excluded.
     */
    public Map<String, BigDecimal> getCategoryBreakdown(Long userId) {
        List<Transaction> transactions = transactionRepository.findByUserIdOrderByTransactionDateDesc(userId);

        return transactions.stream()
                .filter(t -> !isIncome(t))
                .collect(Collectors.groupingBy(
                        t -> t.getCategory().name(),
                        LinkedHashMap::new,
                        Collectors.reducing(BigDecimal.ZERO, t -> t.getAmount().abs(), BigDecimal::add)
                ));
    }

    public String getCreditScoreRating(int score) {
        if (score >= 800) return "Excellent";
        if (score >= 740) return "Very Good";
        if (score >= 670) return "Good";
        if (score >= 580) return "Fair";
        return "Poor";
    }

    public String getHabitScoreRating(int score) {
        if (score >= 80) return "Excellent";
        if (score >= 60) return "Good";
        if (score >= 40) return "Fair";
        return "Needs Improvement";
    }
}
