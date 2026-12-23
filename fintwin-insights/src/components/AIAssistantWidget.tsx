import { FormEvent, useEffect, useRef, useState } from 'react';
import { Bot, MessageCircle, Send, Sparkles, X } from 'lucide-react';
import { aiService, DashboardOverviewPayload } from '@/services/api';
import { formatCategoryLabel } from '@/lib/utils';

type ChatMessage = {
  id: number;
  role: 'assistant' | 'user';
  content: string;
};

interface AIAssistantWidgetProps {
  overview: DashboardOverviewPayload | null;
  loading: boolean;
  openSignal?: number;
}

const formatCurrency = (value: number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 0,
  }).format(value || 0);

const suggestedQuestions = [
  'How can I increase my financial health score?',
  'Should I cancel Netflix?',
  'Why is my credit score low?',
  'Where did my money go this month?',
];

const getBiggestCategory = (overview: DashboardOverviewPayload | null) => {
  const entries = Object.entries(overview?.categoryBreakdown || {}).map(([name, amount]) => [name, Number(amount)] as const);
  if (!entries.length) return null;
  const [category, value] = entries.sort((a, b) => b[1] - a[1])[0];
  const total = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const share = total > 0 ? Math.round((value / total) * 100) : 0;
  return { category, value, share };
};

const getTotalSubscriptionSpending = (overview: DashboardOverviewPayload | null) =>
  Number(
    overview?.totalSubscriptionSpending ??
      (overview?.subscriptions || []).reduce((sum, sub) => sum + Number(sub.monthlyAmount || 0), 0)
  );

const getTopSubscription = (overview: DashboardOverviewPayload | null) => {
  const subscriptions = overview?.subscriptions || [];
  if (!subscriptions.length) return null;
  return [...subscriptions].sort((a, b) => Number(b.monthlyAmount || 0) - Number(a.monthlyAmount || 0))[0];
};

const getSubscriptionByName = (overview: DashboardOverviewPayload | null, name: string) => {
  return (overview?.subscriptions || []).find((subscription) =>
    subscription.serviceName.toLowerCase().includes(name.toLowerCase())
  ) || null;
};

const FLEXIBLE_CATEGORIES = new Set([
  'FOOD_DINING',
  'FOOD',
  'SHOPPING',
  'ENTERTAINMENT',
  'FITNESS',
  'TRANSPORT',
  'EDUCATION',
  'MISCELLANEOUS',
]);

const formatShare = (value: number, total: number) =>
  total > 0 ? `${Math.round((value / total) * 100)}%` : '0%';

const getSortedCategories = (overview: DashboardOverviewPayload | null) =>
  Object.entries(overview?.categoryBreakdown || {})
    .map(([name, amount]) => [name, Number(amount || 0)] as const)
    .filter(([, amount]) => amount > 0)
    .sort((a, b) => b[1] - a[1]);

const buildSavingRecommendations = (overview: DashboardOverviewPayload | null) => {
  const sorted = getSortedCategories(overview);
  const flexible = sorted.filter(([name]) => FLEXIBLE_CATEGORIES.has(name));
  const topOverall = sorted[0] || null;
  const topFlexible = flexible[0] || null;
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const totalIncome = Number(overview?.totalIncome || 0);
  const netSavings = Number(overview?.savings ?? (totalIncome - totalExpenses));
  const savingsRatio = Math.round(Number(overview?.savingsRatio || 0) * 100);
  const stability = Math.round(Number(overview?.spendingStability || 0) * 100);
  const subscriptions = overview?.subscriptions || [];
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);
  const recommendations: string[] = [];

  if (topFlexible) {
    const [category, amount] = topFlexible;
    const fixedContext =
      topOverall && topOverall[0] !== category && !FLEXIBLE_CATEGORIES.has(topOverall[0])
        ? `Your largest category overall is ${formatCategoryLabel(topOverall[0])} at ${formatCurrency(topOverall[1])} (${formatShare(topOverall[1], totalExpenses)} of expenses) and is likely fixed, so `
        : '';
    recommendations.push(
      `${fixedContext}focus on ${formatCategoryLabel(category)} — ${formatCurrency(amount)} (${formatShare(amount, totalExpenses)} of total expenses) — by setting a monthly cap and planning those purchases before spending.`
    );
  } else if (topOverall) {
    recommendations.push(
      `Your largest category is ${formatCategoryLabel(topOverall[0])} at ${formatCurrency(topOverall[1])} (${formatShare(topOverall[1], totalExpenses)} of total expenses). Review this category for avoidable costs before cutting essentials.`
    );
  } else {
    recommendations.push('Upload categorized transactions so I can identify the largest spending category to target.');
  }

  if (savingsRatio < 20) {
    recommendations.push(
      `Your net savings are ${formatCurrency(netSavings)} on ${formatCurrency(totalIncome)} income (${savingsRatio}% savings ratio), below the 20% benchmark. Automate a transfer to savings after each income credit and trim the flexible category above first.`
    );
  } else {
    recommendations.push(
      `Your net savings are ${formatCurrency(netSavings)} on ${formatCurrency(totalIncome)} income (${savingsRatio}% savings ratio). Protect this surplus by automating a transfer to savings after income credits; spending stability is ${stability}%, so set weekly spending limits to smooth out large irregular outflows.`
    );
  }

  if (subscriptions.length) {
    const names = [...subscriptions]
      .sort((a, b) => Number(b.monthlyAmount || 0) - Number(a.monthlyAmount || 0))
      .map((sub) => `${sub.serviceName} ${formatCurrency(Number(sub.monthlyAmount || 0))}/month`)
      .join(', ');
    const wasteText =
      waste > 0
        ? `Confirmed waste is ${formatCurrency(waste)}/month from duplicate same-month charges—resolve those duplicate charges first. `
        : `Confirmed waste from duplicate charges is ${formatCurrency(waste)}/month, so do not cancel automatically. `;
    const overlapNote =
      subscriptions.length > 1
        ? 'Review whether any services overlap in use (for example video streaming services) and keep the ones you use most.'
        : 'Review how often you use it before renewing.';
    recommendations.push(
      `Subscriptions total ${formatCurrency(totalSubSpending)}/month (${formatShare(totalSubSpending, totalExpenses)} of expenses): ${names}. ${wasteText}${overlapNote}`
    );
  } else if (flexible.length > 1) {
    const [category, amount] = flexible[1];
    recommendations.push(
      `Your next flexible category is ${formatCategoryLabel(category)} at ${formatCurrency(amount)} (${formatShare(amount, totalExpenses)} of total expenses); set a spending cap there after addressing the largest category.`
    );
  } else {
    recommendations.push(
      `No recurring subscriptions were detected. Keep reviewing your largest flexible category (${topFlexible ? formatCategoryLabel(topFlexible[0]) : 'none detected'}) so recurring costs do not build up unnoticed.`
    );
  }

  while (recommendations.length < 3) {
    recommendations.push(
      `Track your ${Number(overview?.transactionCount || 0)} stored transactions regularly and adjust the budget using actual category totals.`
    );
  }
  return recommendations.slice(0, 3);
};

const buildFullAnalysis = (overview: DashboardOverviewPayload | null) => {
  const totalIncome = Number(overview?.totalIncome || 0);
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const netSavings = Number(overview?.savings ?? totalIncome - totalExpenses);
  const savingsRatio = Math.round(Number(overview?.savingsRatio || 0) * 100);
  const sorted = getSortedCategories(overview);
  const top = sorted[0] || null;
  const topCategories = sorted
    .slice(0, 5)
    .map(
      ([name, amount]) =>
        `${formatCategoryLabel(name)} ${formatCurrency(amount)} (${formatShare(amount, totalExpenses)})`
    )
    .join(', ');
  const subscriptions = overview?.subscriptions || [];
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);
  const recommendations = buildSavingRecommendations(overview);

  const subscriptionText = subscriptions.length
    ? `Total subscription spending is ${formatCurrency(totalSubSpending)}/month (${formatShare(totalSubSpending, totalExpenses)} of total expenses). Breakdown: ${[...subscriptions]
        .sort((a, b) => Number(b.monthlyAmount || 0) - Number(a.monthlyAmount || 0))
        .map(
          (sub) =>
            `${sub.serviceName} ${formatCurrency(Number(sub.monthlyAmount || 0))}/month (${sub.occurrenceCount} recorded charge(s))`
        )
        .join('; ')}. Actual confirmed subscription waste is ${formatCurrency(waste)}/month: ${
        waste > 0
          ? 'this comes from duplicate/repeated same-month subscription charges in your stored records. '
          : 'no duplicate same-month subscription charges were found in your stored records. '
      }Recurring subscriptions are not automatically unnecessary expenses, and a bank statement does not show usage, so review each service based on how much you use it.`
    : 'No recurring subscriptions were detected; Total subscription spending is ₹0/month and actual confirmed subscription waste is ₹0/month.';

  return [
    `Financial analysis from your ${Number(overview?.transactionCount || 0)} stored transactions:`,
    `- Total income: ${formatCurrency(totalIncome)}`,
    `- Total expenses: ${formatCurrency(totalExpenses)}`,
    `- Net savings: ${formatCurrency(netSavings)}`,
    `- Savings ratio: ${savingsRatio}% (${formatCurrency(netSavings)} / ${formatCurrency(totalIncome)} income)`,
    top
      ? `- Highest spending category: ${formatCategoryLabel(top[0])} ${formatCurrency(top[1])} (${formatShare(top[1], totalExpenses)} of total expenses)`
      : '- Highest spending category: not available (no expense category data)',
    topCategories ? `- Top spending categories: ${topCategories}` : '',
    `- Subscription breakdown: ${subscriptionText}`,
    '- Three personalized saving recommendations:',
    ...recommendations.map((recommendation, index) => `  ${index + 1}. ${recommendation}`),
  ]
    .filter(Boolean)
    .join('\n');
};

const buildSubscriptionSummary = (overview: DashboardOverviewPayload | null) => {
  const subscriptions = overview?.subscriptions || [];
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  if (!subscriptions.length) {
    return `No recurring subscription charges were detected in your ${Number(overview?.transactionCount || 0)} stored transactions. Total subscription spending is ₹0/month and actual confirmed subscription waste is ₹0/month.`;
  }
  const list = [...subscriptions]
    .sort((a, b) => Number(b.monthlyAmount || 0) - Number(a.monthlyAmount || 0))
    .map(
      (sub) =>
        `${sub.serviceName} — ${formatCurrency(Number(sub.monthlyAmount || 0))}/month (${sub.occurrenceCount} recorded charge(s))`
    )
    .join('; ');
  return `Total subscription spending is ${formatCurrency(totalSubSpending)}/month (${formatShare(totalSubSpending, totalExpenses)} of total expenses) across ${subscriptions.length} recurring service(s): ${list}. Actual confirmed subscription waste is ${formatCurrency(waste)}/month ${
    waste > 0
      ? 'from duplicate/repeated same-month charges.'
      : 'because no duplicate same-month charges were found.'
  } Recurring subscriptions are not automatically unnecessary expenses; a bank statement does not show usage, so review each service before deciding to cancel or keep it.`;
};

const buildSpecificSubscriptionAdvice = (overview: DashboardOverviewPayload | null, serviceName: string) => {
  const subscription = getSubscriptionByName(overview, serviceName);
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);
  if (!subscription) {
    const topSubscription = getTopSubscription(overview);
    return topSubscription
      ? `I do not see ${serviceName} in your detected subscriptions. Your biggest recurring charge is ${topSubscription.serviceName} at ${formatCurrency(Number(topSubscription.monthlyAmount || 0))}/month, so review that first.`
      : `I do not see ${serviceName} in your detected subscriptions yet. Upload a broader transaction history if you want me to check recurring entertainment spend.`;
  }
  const monthlyAmount = Number(subscription.monthlyAmount || 0);
  const wasteText =
    waste > 0
      ? `Your recorded duplicate-charge subscription waste is ${formatCurrency(waste)}/month, so check those duplicate charges first. `
      : 'No duplicate same-month subscription charges were found, so it is not automatically waste. ';
  return `${subscription.serviceName} is in your stored subscriptions at ${formatCurrency(monthlyAmount)}/month (${subscription.occurrenceCount} recorded charge(s)). Total subscription spending across all services is ${formatCurrency(totalSubSpending)}/month. ${wasteText}A bank statement does not show how often you use ${subscription.serviceName}, so it is not automatically an unnecessary expense; cancel or downgrade only if you use it less than the ${formatCurrency(monthlyAmount)}/month cost is worth to you.`;
};

const buildHabitScoreAdvice = (overview: DashboardOverviewPayload | null) => {
  const savingsRatio = Math.round(Number(overview?.savingsRatio || 0) * 100);
  const stability = Math.round(Number(overview?.spendingStability || 0) * 100);
  const biggestCategory = getBiggestCategory(overview);
  const totalIncome = Number(overview?.totalIncome || 0);
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const netSavings = Number(overview?.savings ?? totalIncome - totalExpenses);
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);
  const recommendations = buildSavingRecommendations(overview);

  return [
    `Your financial habit score is ${overview?.financialHabitScore ?? 0}/100 (${overview?.habitScoreRating ?? 'Unavailable'}).`,
    `Your stored transactions show ${formatCurrency(totalIncome)} income and ${formatCurrency(totalExpenses)} expenses, leaving ${formatCurrency(netSavings)} in net savings.`,
    `Savings ratio is ${savingsRatio}% and spending stability is ${stability}%.`,
    biggestCategory
      ? `Your largest category is ${formatCategoryLabel(biggestCategory.category)} at ${formatCurrency(biggestCategory.value)} (${biggestCategory.share}% of total expenses).`
      : 'Category concentration cannot be measured yet because there is not enough spending data.',
    `Total subscription spending is ${formatCurrency(totalSubSpending)}/month; confirmed duplicate-charge waste is ${formatCurrency(waste)}/month. Review subscriptions for actual use rather than cancelling automatically.`,
    `Practical steps based on your data: 1. ${recommendations[0]} 2. ${recommendations[1]} 3. ${recommendations[2]}`,
  ].join(' ');
};

const buildCreditScoreAdvice = (overview: DashboardOverviewPayload | null) => {
  const savingsRatio = Math.round(Number(overview?.savingsRatio || 0) * 100);
  const stability = Math.round(Number(overview?.spendingStability || 0) * 100);
  const biggestCategory = getBiggestCategory(overview);
  const topSubscription = getTopSubscription(overview);
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const totalIncome = Number(overview?.totalIncome || 0);
  const totalSubSpending = getTotalSubscriptionSpending(overview);
  const waste = Number(overview?.subscriptionWaste || 0);

  return [
    `Your current FinTwin credit score is ${overview?.creditScore ?? 0} (${overview?.creditScoreRating ?? 'Unavailable'}).`,
    `It reflects total income of ${formatCurrency(totalIncome)}, total expenses of ${formatCurrency(totalExpenses)}, a savings ratio of ${savingsRatio}%, and spending stability of ${stability}%.`,
    savingsRatio < 20
      ? `A major reason it is being held back is low savings discipline at ${savingsRatio}%.`
      : `Savings discipline is helping at ${savingsRatio}%.`,
    stability < 65
      ? `Spending stability is ${stability}%, which signals irregular cash-flow behavior.`
      : `Spending stability is ${stability}%, so volatility is not the main drag.`,
    biggestCategory
      ? `${formatCategoryLabel(biggestCategory.category)} makes up ${biggestCategory.share}% of your spending (${formatCurrency(biggestCategory.value)}), which creates concentration risk.`
      : 'Category concentration cannot be measured yet because there is not enough spending data.',
    `Total subscription spending is ${formatCurrency(totalSubSpending)}/month with confirmed duplicate-charge waste of ${formatCurrency(waste)}/month${
      topSubscription
        ? `; the largest recurring service is ${topSubscription.serviceName} at ${formatCurrency(Number(topSubscription.monthlyAmount || 0))}/month`
        : ''
    }. Review usage rather than cancelling all subscriptions automatically.`,
  ].join(' ');
};

const buildIncomeSavingsAdvice = (overview: DashboardOverviewPayload | null) => {
  const totalIncome = Number(overview?.totalIncome || 0);
  const totalExpenses = Number(overview?.totalExpenses ?? overview?.monthlySpending ?? 0);
  const netSavings = Number(overview?.savings ?? totalIncome - totalExpenses);
  const savingsRatio = Math.round(Number(overview?.savingsRatio || 0) * 100);
  return [
    `Total income from your stored transactions is ${formatCurrency(totalIncome)}.`,
    `Total expenses are ${formatCurrency(totalExpenses)}, leaving ${formatCurrency(netSavings)} in net savings.`,
    `Your savings ratio is ${savingsRatio}%.`,
    savingsRatio >= 20
      ? 'That is at or above the 20% benchmark, so keep protecting your monthly surplus.'
      : 'Target at least 20% by trimming your largest flexible spending category first.',
  ].join(' ');
};

const buildFeaturesReply = (overview: DashboardOverviewPayload | null) =>
  [
    `FinTwin gives you a complete money command center grounded in your ${Number(overview?.transactionCount || 0)} stored transactions:`,
    '- Live dashboard for income, expenses, savings, score, and daily spending trends',
    '- Credit score and financial habit score tracking from your stored transactions',
    '- Automatic category and subscription detection, including single-month statements',
    '- Subscription spending vs confirmed duplicate-charge waste analysis',
    '- Personalized recommendations computed from your actual income, spending, and recurring costs',
  ].join('\n');

const generateReply = (rawQuestion: string, overview: DashboardOverviewPayload | null, loading: boolean) => {
  if (loading || !overview) {
    return 'I am syncing your dashboard right now. Ask again in a moment and I can answer with your latest FinTwin metrics.';
  }

  const question = rawQuestion.toLowerCase();
  const subscriptions = overview.subscriptions || [];
  const mentionedSubscriptions = subscriptions.filter((subscription) => {
    const name = subscription.serviceName.toLowerCase();
    if (question.includes(name)) return true;
    const firstWord = name.split(/\s+/)[0];
    return (
      firstWord.length >= 4 &&
      question.includes(firstWord) &&
      ['cancel', 'subscription', 'recurring', 'keep', 'worth', 'review'].some((keyword) =>
        question.includes(keyword)
      )
    );
  });

  const asksIncome = question.includes('income') || question.includes('salary') || question.includes('earn');
  const asksExpenses =
    question.includes('expense') ||
    question.includes('expenses') ||
    question.includes('expenditure') ||
    question.includes('total spending') ||
    question.includes('total spend') ||
    question.includes('monthly spending') ||
    question.includes('overall spending') ||
    question.includes('how much did i spend in total');
  const asksSavings =
    question.includes('savings') ||
    question.includes('saving ratio') ||
    question.includes('net saving') ||
    question.includes('how much did i save') ||
    question.includes('how much do i save');
  const asksHighestCategory =
    ((question.includes('highest') ||
      question.includes('biggest') ||
      question.includes('largest') ||
      question.includes('top')) &&
      (question.includes('category') || question.includes('spending') || question.includes('expense'))) ||
    question.includes('highest spending category') ||
    question.includes('biggest spending category') ||
    question.includes('largest spending category');
  const asksSubscriptions =
    question.includes('subscription') || question.includes('recurring') || question.includes('waste');
  const asksRecommendations =
    question.includes('recommend') ||
    question.includes('advice') ||
    question.includes('tips') ||
    question.includes('ways to save') ||
    question.includes('how can i save') ||
    question.includes('how to save') ||
    question.includes('save more') ||
    question.includes('cut costs') ||
    question.includes('reduce spending') ||
    (question.includes('three') && question.includes('saving')) ||
    /\b3\s+(ways|tips|recommendations|saving)/.test(question);

  const coreMetricCount = [asksIncome, asksExpenses, asksSavings, asksHighestCategory, asksSubscriptions].filter(Boolean).length;
  const fullAnalysis =
    [
      'financial analysis',
      'full analysis',
      'complete analysis',
      'detailed analysis',
      'analyze my finances',
      'analyse my finances',
      'analyze my spending',
      'analyse my spending',
      'financial overview',
      'financial summary',
      'overall financial',
      'financial breakdown',
      'complete financial',
      'full financial',
      'spending analysis',
      'spending breakdown',
      'where did my money go',
      'where did all my money go',
      'breakdown of my finances',
    ].some((phrase) => question.includes(phrase)) ||
    asksRecommendations ||
    coreMetricCount >= 2;

  const spending =
    fullAnalysis ||
    ((question.includes('where') ||
      question.includes('spending') ||
      question.includes('spend') ||
      question.includes('expense') ||
      question.includes('expenses') ||
      question.includes('category') ||
      question.includes('categories') ||
      question.includes('breakdown') ||
      question.includes('budget')) &&
      !question.match(/how much did i spend on/));

  const credit = question.includes('credit');
  const habit =
    question.includes('habit') ||
    question.includes('financial health') ||
    question.includes('health score') ||
    question.includes('improve') ||
    question.includes('increase') ||
    (question.includes('score') && !credit);
  const incomeSavings =
    asksIncome || asksSavings || question.includes('salary') || question.includes('save');
  const transactionCount =
    question.includes('how many') ||
    question.includes('number of transactions') ||
    question.includes('transaction count');
  const features =
    question.includes('feature') ||
    question.includes('what can you') ||
    question.includes('what can fintwin') ||
    question.includes('how does fintwin');

  const sections: string[] = [];
  if (fullAnalysis) {
    sections.push(buildFullAnalysis(overview));
  } else {
    if (spending) sections.push(buildFullAnalysis(overview));
    if (asksSubscriptions && !mentionedSubscriptions.length) sections.push(buildSubscriptionSummary(overview));
    if (incomeSavings) sections.push(buildIncomeSavingsAdvice(overview));
  }
  for (const subscription of mentionedSubscriptions) {
    sections.push(buildSpecificSubscriptionAdvice(overview, subscription.serviceName));
  }
  if (credit) sections.push(buildCreditScoreAdvice(overview));
  if (habit) sections.push(buildHabitScoreAdvice(overview));
  if (transactionCount) {
    sections.push(
      `Your account currently has ${Number(overview.transactionCount || 0)} stored transactions. Total income is ${formatCurrency(Number(overview.totalIncome || 0))}, total expenses are ${formatCurrency(Number(overview.totalExpenses ?? overview.monthlySpending ?? 0))}, and net savings are ${formatCurrency(Number(overview.savings ?? Number(overview.totalIncome || 0) - Number(overview.totalExpenses ?? overview.monthlySpending ?? 0)))}.`
    );
  }
  if (features) sections.push(buildFeaturesReply(overview));
  if (!sections.length) sections.push(buildFullAnalysis(overview));
  return sections.join('\n\n');
};

const AIAssistantWidget = ({ overview, loading, openSignal }: AIAssistantWidgetProps) => {
  const [isOpen, setIsOpen] = useState(false);
  const [input, setInput] = useState('');
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 1,
      role: 'assistant',
      content: 'Hi, I am your AI Financial Coach. Ask how to increase your score, whether to cancel Netflix, or why your credit score is low.',
    },
  ]);
  const [isThinking, setIsThinking] = useState(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const nextMessageIdRef = useRef(2);

  useEffect(() => {
    if (isOpen) {
      bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, isThinking, isOpen]);

  useEffect(() => {
    if (openSignal && openSignal > 0) {
      setIsOpen(true);
    }
  }, [openSignal]);

  const sendQuestion = async (question: string) => {
    const trimmedQuestion = question.trim();
    if (!trimmedQuestion || isThinking) return;

    const userMessage: ChatMessage = {
      id: nextMessageIdRef.current++,
      role: 'user',
      content: trimmedQuestion,
    };
    setMessages((prev) => [...prev, userMessage]);
    setInput('');
    setIsThinking(true);

    let reply: string;
    try {
      const response = await aiService.chat(trimmedQuestion);
      reply = response.data.data?.reply?.trim() || generateReply(trimmedQuestion, overview, loading);
    } catch {
      // Backend AI unavailable or not configured — keep the built-in rule-based coach working.
      reply = generateReply(trimmedQuestion, overview, loading);
    }

    const assistantMessage: ChatMessage = {
      id: nextMessageIdRef.current++,
      role: 'assistant',
      content: reply,
    };
    setMessages((prev) => [...prev, assistantMessage]);
    setIsThinking(false);
  };

  const onSend = (event: FormEvent) => {
    event.preventDefault();
    const question = input.trim();
    if (!question || isThinking) return;

    void sendQuestion(question);
  };

  return (
    <div className="fixed bottom-6 right-6 z-[70]">
      {isOpen ? (
        <div className="w-[92vw] max-w-sm h-[70vh] max-h-[560px] rounded-2xl border border-border/70 bg-[linear-gradient(160deg,hsl(0_0%_100%),hsl(220_20%_98%))] shadow-[0_24px_80px_hsl(239_84%_67%/0.28)] backdrop-blur-sm overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-border/70 bg-[linear-gradient(120deg,hsl(239_84%_67%/.16),hsl(160_84%_39%/.10))]">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-lg bg-primary/20 text-primary flex items-center justify-center">
                  <Bot className="w-4 h-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-foreground">AI Financial Coach</p>
                  <p className="text-[11px] text-muted-foreground">Bottom-right money guidance</p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setIsOpen(false)}
                className="w-8 h-8 inline-flex items-center justify-center rounded-md border border-border/70 bg-background/80 text-muted-foreground hover:text-foreground"
                aria-label="Close assistant"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto px-3 py-3 space-y-3 bg-[radial-gradient(circle_at_top_right,hsl(239_84%_67%/.07),transparent_45%)]">
            <div className="flex flex-wrap gap-2">
              {suggestedQuestions.map((question) => (
                <button
                  key={question}
                  type="button"
                  onClick={() => void sendQuestion(question)}
                  disabled={isThinking}
                  className="rounded-full border border-primary/20 bg-primary/5 px-3 py-1.5 text-[11px] font-medium text-foreground transition-colors hover:bg-primary/10 disabled:opacity-50"
                >
                  {question}
                </button>
              ))}
            </div>

            {messages.map((message) => (
              <div
                key={message.id}
                className={`flex ${message.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[86%] rounded-2xl px-3 py-2 text-sm whitespace-pre-wrap leading-relaxed ${
                    message.role === 'user'
                      ? 'bg-primary text-primary-foreground rounded-br-sm'
                      : 'bg-card border border-border/70 text-card-foreground rounded-bl-sm'
                  }`}
                >
                  {message.content}
                </div>
              </div>
            ))}

            {isThinking && (
              <div className="flex justify-start">
                <div className="max-w-[86%] rounded-2xl rounded-bl-sm border border-border/70 bg-card px-3 py-2 text-sm text-muted-foreground">
                  Thinking...
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form onSubmit={onSend} className="p-3 border-t border-border/70 bg-background/95">
            <div className="flex items-center gap-2 rounded-xl border border-border/70 bg-card px-2 py-2">
              <input
                value={input}
                onChange={(event) => setInput(event.target.value)}
                placeholder="Ask about your score, Netflix, or credit profile..."
                disabled={isThinking}
                className="flex-1 bg-transparent outline-none text-sm text-foreground placeholder:text-muted-foreground disabled:opacity-60"
              />
              <button
                type="submit"
                disabled={isThinking}
                className="inline-flex items-center gap-1 rounded-lg bg-primary text-primary-foreground px-3 py-1.5 text-xs font-semibold hover:opacity-90 transition-opacity disabled:opacity-50"
              >
                <Send className="w-3.5 h-3.5" /> {isThinking ? '...' : 'Send'}
              </button>
            </div>
          </form>
        </div>
      ) : null}

      <button
        type="button"
        onClick={() => setIsOpen((open) => !open)}
        className="ml-auto mt-3 inline-flex items-center gap-2 rounded-full border border-primary/40 bg-[linear-gradient(120deg,hsl(239_84%_67%),hsl(200_84%_54%))] text-white px-4 py-3 shadow-[0_16px_48px_hsl(239_84%_67%/0.38)] hover:scale-[1.02] transition-transform"
        aria-label="Open AI Financial Coach"
      >
        <MessageCircle className="w-4 h-4" />
        <span className="text-sm font-semibold">Coach Chat</span>
        <Sparkles className="w-4 h-4" />
      </button>
    </div>
  );
};

export default AIAssistantWidget;