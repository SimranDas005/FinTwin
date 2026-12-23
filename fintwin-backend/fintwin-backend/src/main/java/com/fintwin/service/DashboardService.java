package com.fintwin.service;

import com.fintwin.dto.DashboardOverviewDTO;
import com.fintwin.dto.SubscriptionDTO;
import com.fintwin.dto.TransactionDTO;
import com.fintwin.model.AnalyticsResult;
import com.fintwin.model.Transaction;
import com.fintwin.model.Transaction.TransactionType;
import com.fintwin.model.User;
import com.fintwin.repository.TransactionRepository;
import com.fintwin.repository.UserRepository;
import com.fintwin.util.TransactionCategorizationUtil;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

/**
 * Service for assembling the dashboard overview response.
 * All totals and trends are computed from the user's stored transactions.
 */
@Service
public class DashboardService {

    @Autowired
    private AnalyticsService analyticsService;

    @Autowired
    private SubscriptionService subscriptionService;

    @Autowired
    private TransactionRepository transactionRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private TransactionService transactionService;

    @Autowired
    private TransactionCategorizationUtil categorizationUtil;

    /**
     * Build the full dashboard overview for a user.
     */
    public DashboardOverviewDTO getOverview(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));

        AnalyticsResult analytics = analyticsService.getOrCompute(userEmail);
        List<SubscriptionDTO> subscriptions = subscriptionService.getUserSubscriptions(userEmail);
        Map<String, BigDecimal> breakdown = analyticsService.getCategoryBreakdown(user.getId());

        List<Transaction> transactions = transactionRepository
                .findByUserIdOrderByTransactionDateDesc(user.getId());

        List<Transaction> expenseTransactions = transactions.stream()
                .filter(t -> !isIncome(t))
                .toList();

        BigDecimal totalIncome = transactions.stream()
                .filter(this::isIncome)
                .map(t -> safeAmount(t).abs())
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        BigDecimal totalExpenses = expenseTransactions.stream()
                .map(t -> safeAmount(t).abs())
                .reduce(BigDecimal.ZERO, BigDecimal::add);

        BigDecimal savings = totalIncome.subtract(totalExpenses);

        // Daily expense totals in chronological order for the spending trend chart.
        Map<String, BigDecimal> dailyTotals = new TreeMap<>();
        for (Transaction t : expenseTransactions) {
            if (t.getTransactionDate() == null) continue;
            String dateKey = t.getTransactionDate().toString();
            dailyTotals.merge(dateKey, safeAmount(t).abs(), BigDecimal::add);
        }
        Map<String, BigDecimal> spendingTrend = new LinkedHashMap<>(dailyTotals);

        List<TransactionDTO> topTransactions = expenseTransactions.stream()
                .sorted(Comparator.comparing((Transaction t) -> safeAmount(t).abs()).reversed())
                .limit(5)
                .map(transactionService::toDTO)
                .toList();

        return DashboardOverviewDTO.builder()
                .financialHabitScore(analytics.getFinancialHabitScore())
                .creditScore(analytics.getCreditScore())
                .totalSubscriptionSpending(analytics.getTotalSubscriptionSpending())
                .subscriptionWaste(analytics.getSubscriptionWaste())
                .monthlySpending(totalExpenses)
                .totalIncome(totalIncome)
                .totalExpenses(totalExpenses)
                .savings(savings)
                .savingsRatio(analytics.getSavingsRatio())
                .spendingStability(analytics.getSpendingStability())
                .transactionCount(transactions.size())
                .spendingTrend(spendingTrend)
                .categoryBreakdown(breakdown)
                .subscriptions(subscriptions)
                .topTransactions(topTransactions)
                .creditScoreRating(analyticsService.getCreditScoreRating(analytics.getCreditScore()))
                .habitScoreRating(analyticsService.getHabitScoreRating(analytics.getFinancialHabitScore()))
                .build();
    }

    private boolean isIncome(Transaction transaction) {
        TransactionType type = transaction.getTransactionType();
        if (type != null) {
            return type == TransactionType.INCOME;
        }
        return categorizationUtil.isIncomeLike(transaction.getDescription());
    }

    private BigDecimal safeAmount(Transaction transaction) {
        return transaction.getAmount() == null ? BigDecimal.ZERO : transaction.getAmount();
    }
}
