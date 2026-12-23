package com.fintwin.service;

import com.fintwin.dto.SubscriptionDTO;
import com.fintwin.model.Subscription;
import com.fintwin.model.Transaction;
import com.fintwin.model.User;
import com.fintwin.repository.SubscriptionRepository;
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
import java.time.YearMonth;
import java.util.*;
import java.util.stream.Collectors;

/**
 * Service for detecting and managing recurring subscription payments.
 *
 * Detection logic:
 *  - Transactions flagged as subscriptions (keyword match) are grouped by service name.
 *  - Every detected subscription service is persisted, including services that appear
 *    only once in a single-month statement.
 *  - Monthly amount = average amount across all occurrences.
 */
@Service
public class SubscriptionService {

    private static final Logger logger = LoggerFactory.getLogger(SubscriptionService.class);

    @Autowired
    private SubscriptionRepository subscriptionRepository;

    @Autowired
    private TransactionRepository transactionRepository;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private TransactionCategorizationUtil categorizationUtil;

    /**
     * Detect subscriptions for a user and persist them.
     */
    @Transactional
    public List<SubscriptionDTO> detectAndSaveSubscriptions(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));

        List<Transaction> subscriptionTransactions =
                transactionRepository.findByUserIdAndIsSubscriptionTrue(user.getId());

        // Group by normalized service name
        Map<String, List<Transaction>> grouped = subscriptionTransactions.stream()
                .collect(Collectors.groupingBy(t -> {
                    String name = categorizationUtil.getSubscriptionServiceName(t.getDescription());
                    return name != null ? name : categorizationUtil.normalize(t.getDescription());
                }));

        // Clear old subscriptions and rebuild
        subscriptionRepository.deleteByUserId(user.getId());

        List<Subscription> subscriptions = new ArrayList<>();
        for (Map.Entry<String, List<Transaction>> entry : grouped.entrySet()) {
            String serviceName = entry.getKey();
            List<Transaction> txs = entry.getValue();

            BigDecimal avgAmount = txs.stream()
                    .map(Transaction::getAmount)
                    .reduce(BigDecimal.ZERO, BigDecimal::add)
                    .divide(BigDecimal.valueOf(txs.size()), 2, RoundingMode.HALF_UP);

            Subscription sub = Subscription.builder()
                    .user(user)
                    .serviceName(serviceName)
                    .monthlyAmount(avgAmount)
                    .occurrenceCount(txs.size())
                    .isActive(true)
                    .build();

            subscriptions.add(subscriptionRepository.save(sub));
        }

        logger.info("Detected {} subscriptions for user {}", subscriptions.size(), userEmail);

        return subscriptions.stream().map(this::toDTO).toList();
    }

    /**
     * Get all active subscriptions for a user.
     */
    public List<SubscriptionDTO> getUserSubscriptions(String userEmail) {
        User user = userRepository.findByEmail(userEmail)
                .orElseThrow(() -> new IllegalArgumentException("User not found"));

        List<Subscription> subs = subscriptionRepository.findByUserIdAndIsActiveTrue(user.getId());
        if (subs.isEmpty()) {
            // Auto-detect if none found
            return detectAndSaveSubscriptions(userEmail);
        }
        return subs.stream().map(this::toDTO).toList();
    }

    /**
     * Total recurring subscription spending per month for a user. This is the
     * total cost of detected active subscriptions, not all of which is waste.
     */
    public BigDecimal getTotalSubscriptionSpending(Long userId) {
        BigDecimal total = subscriptionRepository.sumMonthlyAmountByUserId(userId);
        return total != null ? total : BigDecimal.ZERO;
    }

    /**
     * Confirmed subscription waste per month: only extra charges for the same
     * service within the same calendar month (duplicate/repeated billing) are
     * counted. A bank statement does not contain usage/engagement data, so
     * active recurring subscriptions are never automatically classified as waste.
     */
    public BigDecimal getTotalSubscriptionWaste(Long userId) {
        List<Transaction> subscriptionTransactions =
                transactionRepository.findByUserIdAndIsSubscriptionTrue(userId);
        if (subscriptionTransactions == null || subscriptionTransactions.isEmpty()) {
            return BigDecimal.ZERO;
        }

        Map<String, Map<YearMonth, List<Transaction>>> chargesByServiceAndMonth = new LinkedHashMap<>();
        for (Transaction transaction : subscriptionTransactions) {
            if (transaction.getTransactionDate() == null || transaction.getAmount() == null) continue;
            String serviceName = categorizationUtil.getSubscriptionServiceName(transaction.getDescription());
            if (serviceName == null) {
                serviceName = categorizationUtil.normalize(transaction.getDescription());
            }
            chargesByServiceAndMonth
                    .computeIfAbsent(serviceName, key -> new LinkedHashMap<>())
                    .computeIfAbsent(YearMonth.from(transaction.getTransactionDate()), key -> new ArrayList<>())
                    .add(transaction);
        }

        BigDecimal waste = BigDecimal.ZERO;
        for (Map<YearMonth, List<Transaction>> monthlyCharges : chargesByServiceAndMonth.values()) {
            for (List<Transaction> charges : monthlyCharges.values()) {
                if (charges.size() < 2) continue;

                BigDecimal largest = BigDecimal.ZERO;
                BigDecimal total = BigDecimal.ZERO;
                for (Transaction charge : charges) {
                    BigDecimal amount = charge.getAmount().abs();
                    total = total.add(amount);
                    if (amount.compareTo(largest) > 0) {
                        largest = amount;
                    }
                }
                // Keep one expected charge for the service in that month; extra
                // charges within the same month are confirmed duplicate billing.
                waste = waste.add(total.subtract(largest));
            }
        }
        return waste.setScale(2, RoundingMode.HALF_UP);
    }

    public SubscriptionDTO toDTO(Subscription s) {
        return SubscriptionDTO.builder()
                .id(s.getId())
                .serviceName(s.getServiceName())
                .monthlyAmount(s.getMonthlyAmount())
                .occurrenceCount(s.getOccurrenceCount())
                .active(s.isActive())
                .build();
    }
}
