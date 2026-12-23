package com.fintwin.util;

import com.fintwin.model.Transaction.TransactionCategory;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.regex.Pattern;

/**
 * Utility for keyword-based transaction categorization, subscription detection
 * and description normalization.
 */
@Component
public class TransactionCategorizationUtil {

    private record KeywordRule(Pattern pattern, TransactionCategory category) {
    }

    private record SubscriptionRule(Pattern pattern, String serviceName) {
    }

    /** Known subscription services mapped to normalized display names. */
    private static final List<SubscriptionRule> SUBSCRIPTION_RULES = List.of(
            subscription("netflix", "Netflix"),
            subscription("spotify", "Spotify"),
            subscription("amazon prime", "Amazon Prime"),
            subscription("prime video", "Amazon Prime"),
            subscription("hotstar", "Disney+ Hotstar"),
            subscription("disney", "Disney+ Hotstar"),
            subscription("zee5", "ZEE5"),
            subscription("sonyliv", "SonyLIV"),
            subscription("youtube premium", "YouTube Premium"),
            subscription("apple music", "Apple Music"),
            subscription("apple tv", "Apple TV+"),
            subscription("microsoft 365", "Microsoft 365"),
            subscription("office 365", "Microsoft 365"),
            subscription("google one", "Google One"),
            subscription("adobe", "Adobe Creative Cloud"),
            subscription("dropbox", "Dropbox"),
            subscription("slack", "Slack"),
            subscription("notion", "Notion"),
            subscription("github", "GitHub"),
            subscription("icloud", "Apple iCloud")
    );

    private static final Pattern SUBSCRIPTION_GENERIC = compileKeyword("subscription");

    /**
     * Ordered category keywords. Earlier rules win when a description matches
     * more than one category.
     */
    private static final List<KeywordRule> CATEGORY_RULES = buildCategoryRules();

    private static final List<Pattern> INCOME_PATTERNS = buildIncomePatterns();

    private static List<KeywordRule> buildCategoryRules() {
        List<KeywordRule> rules = new ArrayList<>();

        addRules(rules, TransactionCategory.GROCERIES,
                "bigbasket", "big basket", "grocer", "dmart", "d mart", "mart",
                "blinkit", "zepto", "instamart", "supermarket", "super market",
                "kirana", "vegetable", "fruit", "spencer");

        addRules(rules, TransactionCategory.FOOD_DINING,
                "swiggy", "zomato", "dominos", "pizza", "mcdonald", "kfc", "subway",
                "restaurant", "cafe", "coffee", "food", "dinner", "lunch", "breakfast",
                "bakery", "canteen", "dining", "eatery", "snacks", "juice", "meal");

        addRules(rules, TransactionCategory.TRANSPORT,
                "uber", "ola", "rapido", "metro", "petrol", "diesel", "fuel", "cab",
                "taxi", "irctc", "flight", "airline", "indigo", "air india", "bus",
                "train", "toll", "parking", "auto rickshaw", "rickshaw", "travel");

        addRules(rules, TransactionCategory.RENT,
                "rent", "rental", "landlord", "lease", "housing society");

        addRules(rules, TransactionCategory.UTILITIES,
                "electricity", "electric bill", "power bill", "water bill", "water",
                "gas bill", "mobile bill", "phone bill", "internet", "broadband", "wifi",
                "recharge", "utility", "utilities", "bill", "telecom", "airtel", "jio",
                "vodafone", "bsnl", "postpaid", "prepaid", "dth", "cable");

        addRules(rules, TransactionCategory.HEALTHCARE,
                "pharmacy", "medical", "hospital", "clinic", "doctor", "medicine",
                "chemist", "diagnostic", "lab", "dentist", "dental", "optical",
                "vision", "insurance", "prescription");

        addRules(rules, TransactionCategory.FITNESS,
                "gym", "fitness", "yoga", "workout", "health club", "crossfit",
                "zumba", "trainer", "sports");

        addRules(rules, TransactionCategory.ENTERTAINMENT,
                "movie", "movies", "cinema", "pvr", "inox", "theatre", "theater",
                "concert", "gaming", "game", "event", "outing", "recreation",
                "amusement", "bowling", "party", "festival");

        addRules(rules, TransactionCategory.EDUCATION,
                "udemy", "byju", "unacademy", "school", "college", "university",
                "tuition", "book", "books", "course", "education", "learning",
                "exam", "fees", "workshop", "bootcamp", "tutorial", "study",
                "stationery");

        addRules(rules, TransactionCategory.SHOPPING,
                "amazon", "flipkart", "myntra", "nykaa", "meesho", "ajio",
                "clothing", "apparel", "store", "retail", "mall", "shop", "shopping");

        return List.copyOf(rules);
    }

    private static List<Pattern> buildIncomePatterns() {
        List<Pattern> patterns = new ArrayList<>();
        String[] keywords = {
                "salary", "credit", "refund", "interest", "dividend", "freelance",
                "cashback", "reversal", "received", "deposit", "income", "transfer from",
                "money added", "payroll", "bonus", "stipend"
        };
        for (String keyword : keywords) {
            patterns.add(compileKeyword(keyword));
        }
        return List.copyOf(patterns);
    }

    private static void addRules(List<KeywordRule> rules, TransactionCategory category, String... keywords) {
        for (String keyword : keywords) {
            rules.add(new KeywordRule(compileKeyword(keyword), category));
        }
    }

    private static SubscriptionRule subscription(String keyword, String serviceName) {
        return new SubscriptionRule(compileKeyword(keyword), serviceName);
    }

    private static Pattern compileKeyword(String keyword) {
        String normalized = keyword.toLowerCase(Locale.ROOT).trim().replaceAll("\\s+", " ");
        // Short keywords must match a whole word so "ola" doesn't match "chocolate".
        String regex = normalized.length() <= 5
                ? "\\b" + Pattern.quote(normalized) + "\\b"
                : Pattern.quote(normalized);
        return Pattern.compile(regex);
    }

    /**
     * Normalize a description: lowercase, trim, remove special chars.
     */
    public String normalize(String description) {
        if (description == null) return "";
        return description.toLowerCase(Locale.ROOT).trim()
                .replaceAll("[^a-z0-9\\s]", " ")
                .replaceAll("\\s+", " ")
                .trim();
    }

    /**
     * Categorize an expense based on its description.
     */
    public TransactionCategory categorize(String description) {
        if (description == null) return TransactionCategory.MISCELLANEOUS;

        String normalized = normalize(description);
        if (isSubscriptionNormalized(normalized)) {
            return TransactionCategory.SUBSCRIPTIONS;
        }

        for (KeywordRule rule : CATEGORY_RULES) {
            if (rule.pattern().matcher(normalized).find()) {
                return rule.category();
            }
        }
        return TransactionCategory.MISCELLANEOUS;
    }

    /**
     * Map a category label provided in the CSV (e.g. "Food & Dining") to the enum.
     * Returns null when the label is empty or unknown.
     */
    public TransactionCategory mapCategoryLabel(String label) {
        if (label == null) return null;
        String normalized = label.toLowerCase(Locale.ROOT)
                .replace("&", " and ")
                .replaceAll("[^a-z0-9\\s]", " ")
                .replaceAll("\\s+", " ")
                .trim();
        if (normalized.isEmpty()) return null;

        return switch (normalized) {
            case "groceries", "grocery", "supermarket", "food and grocery" -> TransactionCategory.GROCERIES;
            case "food and dining", "food dining", "dining", "food", "restaurant", "restaurants" -> TransactionCategory.FOOD_DINING;
            case "shopping", "retail" -> TransactionCategory.SHOPPING;
            case "transport", "transportation", "travel", "commute" -> TransactionCategory.TRANSPORT;
            case "rent", "housing" -> TransactionCategory.RENT;
            case "utilities", "utility", "bills", "bill" -> TransactionCategory.UTILITIES;
            case "healthcare", "health", "medical" -> TransactionCategory.HEALTHCARE;
            case "entertainment", "movies", "movies and entertainment" -> TransactionCategory.ENTERTAINMENT;
            case "education", "educational", "learning" -> TransactionCategory.EDUCATION;
            case "subscriptions", "subscription", "ott" -> TransactionCategory.SUBSCRIPTIONS;
            case "fitness", "gym", "sports", "wellness" -> TransactionCategory.FITNESS;
            case "income", "salary", "salary credit" -> TransactionCategory.INCOME;
            case "transfers", "transfer", "upi" -> TransactionCategory.TRANSFERS;
            case "miscellaneous", "misc", "other", "others" -> TransactionCategory.MISCELLANEOUS;
            default -> null;
        };
    }

    /**
     * Check if a transaction is a recurring/subscription service.
     */
    public boolean isSubscription(String description) {
        if (description == null) return false;
        return isSubscriptionNormalized(normalize(description));
    }

    private boolean isSubscriptionNormalized(String normalized) {
        if (normalized.isEmpty()) return false;
        for (SubscriptionRule rule : SUBSCRIPTION_RULES) {
            if (rule.pattern().matcher(normalized).find()) {
                return true;
            }
        }
        return SUBSCRIPTION_GENERIC.matcher(normalized).find();
    }

    /**
     * Get the normalized subscription service name, or null if not a subscription.
     */
    public String getSubscriptionServiceName(String description) {
        if (description == null) return null;
        String normalized = normalize(description);
        for (SubscriptionRule rule : SUBSCRIPTION_RULES) {
            if (rule.pattern().matcher(normalized).find()) {
                return rule.serviceName();
            }
        }
        if (SUBSCRIPTION_GENERIC.matcher(normalized).find()) {
            return normalized;
        }
        return null;
    }

    /**
     * Detect whether a description likely represents income/credit inflow.
     * Used for legacy unsigned CSVs; signed CSVs rely on the amount sign instead.
     */
    public boolean isIncomeLike(String description) {
        if (description == null) return false;
        String normalized = normalize(description);
        if (normalized.contains("credit card")
                && !normalized.contains("cashback")
                && !normalized.contains("refund")) {
            return false;
        }
        for (Pattern pattern : INCOME_PATTERNS) {
            if (pattern.matcher(normalized).find()) {
                return true;
            }
        }
        return false;
    }
}
