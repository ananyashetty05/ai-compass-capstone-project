/**
 * Categorised example prompts for the Route Query page.
 *
 * These are only starting points that fill the prompt box; choosing one
 * never changes routing on its own. `taskType` names the existing task
 * type the example most naturally belongs to (used for a small hint).
 */
export interface RouteExample {
  title: string;
  text: string;
}

export interface ExampleCategory {
  id: string;
  label: string;
  /** lucide icon key, resolved in the component. */
  icon: string;
  taskType: string;
  examples: RouteExample[];
}

export const EXAMPLE_CATEGORIES: ExampleCategory[] = [
  {
    id: 'coding', label: 'Coding', icon: 'code', taskType: 'coding',
    examples: [
      { title: 'Longest common subsequence', text: 'Write a Python function that finds the longest common subsequence of two strings and explain its time and space complexity.' },
      { title: 'Rate limiter', text: 'Implement a token-bucket rate limiter in TypeScript with a clean interface and unit tests.' },
      { title: 'CSV to JSON CLI', text: 'Write a small Go command-line tool that converts a CSV file to JSON, streaming rows so large files do not exhaust memory.' },
      { title: 'Binary search tree', text: 'Implement a binary search tree in Java with insert, delete and in-order traversal, and explain how deletion handles a node with two children.' },
      { title: 'Debounce hook', text: 'Write a React hook called useDebounce in TypeScript, and show how to use it to delay a search request while the user is typing.' },
      { title: 'Web scraper', text: 'Write a Python script that downloads the headlines from a news website\'s front page politely, with a delay between requests, and saves them to a CSV file.' },
    ],
  },
  {
    id: 'debugging', label: 'Debugging', icon: 'bug', taskType: 'coding',
    examples: [
      { title: 'Stale React state', text: 'My React component shows an old value inside a setTimeout callback after state updates. Explain why this happens and how to fix it.' },
      { title: 'Intermittent test failure', text: 'A test passes locally but fails intermittently in CI with a timeout. List the most likely causes and how to isolate each one.' },
      { title: 'Memory growth', text: 'A long-running Python service slowly grows in memory. Describe a systematic way to find the leak.' },
      { title: 'Off-by-one', text: 'This loop should print every element of a list but skips the last one: for i in range(len(items) - 1): print(items[i]). Explain the bug and give two ways to fix it.' },
      { title: 'CORS error', text: 'My browser console shows \'blocked by CORS policy\' when my frontend calls my API on another port. Explain what CORS is and the correct way to fix it.' },
      { title: 'Slow SQL query', text: 'A SQL query on a table with ten million rows takes 40 seconds. List the steps to find out why and the usual fixes, starting with the cheapest.' },
    ],
  },
  {
    id: 'research', label: 'Research', icon: 'search', taskType: 'research',
    examples: [
      { title: 'Retrieval vs fine-tuning', text: 'Compare retrieval-augmented generation with fine-tuning for adding domain knowledge to a language model. When is each the better choice?' },
      { title: 'Literature scan', text: 'Give me an overview of the main approaches to model routing and cascading for large language models, and their trade-offs.' },
      { title: 'Technology comparison', text: 'Compare PostgreSQL and MongoDB for an application with relational data and occasional flexible documents.' },
      { title: 'Vector databases', text: 'Explain how vector databases work and compare three popular options for a small team building semantic search.' },
      { title: 'Federated learning', text: 'Summarise how federated learning works, its main privacy benefits, and the open challenges that limit its use in practice.' },
      { title: 'Cloud costs', text: 'Compare the main ways a startup can reduce its cloud hosting bill, ranked by effort and typical savings.' },
    ],
  },
  {
    id: 'math', label: 'Mathematics', icon: 'sigma', taskType: 'math',
    examples: [
      { title: 'Speed and distance', text: 'A train travels 120 km in 90 minutes. At the same average speed, how long will 400 km take? Show the working.' },
      { title: 'Probability', text: 'Two fair dice are rolled. What is the probability that the sum is at least 9? Explain the counting.' },
      { title: 'Calculus', text: 'Find the derivative of f(x) = x^2 * ln(x) and the x-values where f has a critical point for x > 0.' },
      { title: 'Compound interest', text: 'If I invest 50,000 rupees at 8% interest compounded quarterly, how much will I have after five years? Show the formula and each step.' },
      { title: 'Linear algebra', text: 'Find the eigenvalues and eigenvectors of the matrix [[2, 1], [1, 2]] and explain what they mean geometrically.' },
      { title: 'Proof', text: 'Prove that the square root of 2 is irrational, writing each step so a first-year student can follow it.' },
    ],
  },
  {
    id: 'reasoning', label: 'Reasoning', icon: 'brain', taskType: 'reasoning',
    examples: [
      { title: 'Logic puzzle', text: 'Three people each always tell the truth or always lie. A says B lies, B says C lies, C says A and B both lie. Who tells the truth?' },
      { title: 'Trade-off analysis', text: 'Our team can either ship a feature in two weeks with known tech debt or in six weeks cleanly. Lay out the decision criteria and a recommendation.' },
      { title: 'Estimation', text: 'Estimate how many piano tuners work in a city of two million people, stating each assumption.' },
      { title: 'River crossing', text: 'A farmer must take a wolf, a goat and a cabbage across a river in a boat that carries one item at a time. Find a sequence of trips that never leaves the wrong pair alone.' },
      { title: 'Evaluate an argument', text: 'Is this argument valid? \'All successful startups move fast. Our team moves fast. So our startup will be successful.\' Explain the flaw if there is one.' },
      { title: 'Make vs buy', text: 'Should a ten-person company build its own internal analytics dashboard or buy a SaaS tool? List the criteria, weigh them, and give a recommendation.' },
    ],
  },
  {
    id: 'writing', label: 'Writing', icon: 'pen', taskType: 'creative',
    examples: [
      { title: 'Professional email', text: 'Draft a concise, polite email asking a professor for a one-week extension on a project, with a clear reason and a proposed new date.' },
      { title: 'Cover letter', text: 'Write a cover letter opening paragraph for a software engineering internship, emphasising a machine-learning capstone project.' },
      { title: 'Tone rewrite', text: 'Rewrite this paragraph so it sounds confident but not arrogant: "I think maybe I could possibly help with this task if needed."' },
      { title: 'Product description', text: 'Write a 100-word product description for a reusable water bottle that keeps drinks cold for 24 hours, aimed at college students.' },
      { title: 'Speech opening', text: 'Write a warm, funny 60-second opening for a farewell speech for a colleague who is leaving after ten years.' },
      { title: 'Edit for clarity', text: 'Edit this sentence to be shorter and clearer without changing its meaning: \'In the event that the payment is not received by the due date, a late fee may be applied to your account.\'' },
    ],
  },
  {
    id: 'summarization', label: 'Summarization', icon: 'file', taskType: 'summarization',
    examples: [
      { title: 'Meeting notes', text: 'Summarise the following meeting notes into decisions, action items with owners, and open questions: [paste notes here]' },
      { title: 'Article digest', text: 'Summarise the key arguments of the following article in five bullet points and note any claims that lack evidence: [paste article here]' },
      { title: 'Plain-language summary', text: 'Explain the following legal clause in plain language and list what it obliges each party to do: [paste clause here]' },
      { title: 'Research abstract', text: 'Summarise the following research abstract in two sentences for a non-expert, then list its main limitation: [paste abstract here]' },
      { title: 'Email thread', text: 'Read the following email thread and tell me the final decision, who owns each next step, and any deadline mentioned: [paste thread here]' },
      { title: 'Chapter outline', text: 'Summarise the following book chapter as a short outline with one line per section, then give three key takeaways: [paste chapter here]' },
    ],
  },
  {
    id: 'analysis', label: 'Data analysis', icon: 'chart', taskType: 'analysis',
    examples: [
      { title: 'Interpret results', text: 'A/B test: variant B converted at 5.4% versus 5.0% for A, with 12,000 users each. Is the difference statistically meaningful, and what should we check?' },
      { title: 'SQL query', text: 'Write a SQL query that returns the top three products by revenue per month from orders and order_items tables.' },
      { title: 'Choose a chart', text: 'I have monthly revenue for five regions over two years. Which chart types suit it and what should each highlight?' },
      { title: 'Spot outliers', text: 'Here are monthly sales figures for twelve months: 120, 135, 128, 410, 130, 142, 138, 150, 145, 20, 155, 160. Identify any outliers and suggest how to handle them.' },
      { title: 'Survey results', text: 'In a survey of 200 students, 62% prefer online lectures, but only 40% of those attend the live sessions. What can we conclude, and what is the data not telling us?' },
      { title: 'Churn drivers', text: 'A subscription app lost 8% of users last month. List the analyses I should run to find the main drivers of churn, in order of priority.' },
    ],
  },
  {
    id: 'creative', label: 'Creative', icon: 'sparkles', taskType: 'creative',
    examples: [
      { title: 'Short story', text: 'Write a 300-word science-fiction story about a navigation system that refuses to give directions to a place that no longer exists.' },
      { title: 'Product names', text: 'Suggest ten short, memorable names for a study-planner app for engineering students, each with a one-line rationale.' },
      { title: 'Poem', text: 'Write a four-stanza poem about the first monsoon rain in Pune, in a reflective tone.' },
      { title: 'Taglines', text: 'Write ten catchy taglines for a coffee shop that doubles as a bookstore, in a mix of playful and elegant tones.' },
      { title: 'Dialogue', text: 'Write a short dialogue between a stubborn robot and a patient gardener who is trying to teach it to plant tulips.' },
      { title: 'Worldbuilding', text: 'Describe a floating city powered by wind, covering its government, its daily life, and one serious problem it faces.' },
    ],
  },
  {
    id: 'planning', label: 'Planning', icon: 'list', taskType: 'reasoning',
    examples: [
      { title: 'Study plan', text: 'Create a four-week study plan for learning data structures for placements, with about two hours per weekday.' },
      { title: 'Project roadmap', text: 'Break a final-year web application project into milestones for a team of four over twelve weeks, with deliverables for each.' },
      { title: 'Event schedule', text: 'Plan a one-day technical fest schedule with three parallel tracks, lunch, and a closing ceremony.' },
      { title: 'Trip itinerary', text: 'Plan a four-day trip to Jaipur on a modest budget with a day-by-day itinerary, travel times, and rough costs.' },
      { title: 'Exam revision', text: 'I have three weeks before my operating systems exam and have covered half the syllabus. Build a revision schedule with daily goals and rest days.' },
      { title: 'Product launch', text: 'Create a launch plan for a small mobile app over six weeks, with tasks for marketing, testing and support, and who should own each.' },
    ],
  },
  {
    id: 'structured', label: 'Structured output', icon: 'braces', taskType: 'coding',
    examples: [
      { title: 'Extract to JSON', text: 'Extract the name, date, and amount from this invoice text and return only valid JSON with those three keys: [paste text here]' },
      { title: 'Markdown table', text: 'Compare REST, GraphQL, and gRPC in a markdown table with columns for typing, performance, tooling, and best use case.' },
      { title: 'Classification', text: 'Classify each of these support tickets as bug, feature request, or question, and return a JSON array of {id, label}: [paste tickets here]' },
      { title: 'Resume to JSON', text: 'Parse this resume text into JSON with name, email, skills as an array, and education as an array of {school, year}: [paste resume here]' },
      { title: 'YAML config', text: 'Write a Docker Compose YAML file for a web app with a Postgres database and a Redis cache, with environment variables and a health check.' },
      { title: 'Sentiment table', text: 'Label the sentiment of each review as positive, neutral or negative and return a CSV with columns id, sentiment, one_line_reason: [paste reviews here]' },
    ],
  },
  {
    id: 'explanation', label: 'Technical explanation', icon: 'book', taskType: 'education',
    examples: [
      { title: 'Race conditions', text: 'Explain why a distributed system can experience a race condition and how to prevent it.' },
      { title: 'Learning paradigms', text: 'What are the key differences between supervised and unsupervised learning? Include one example of each.' },
      { title: 'How HTTPS works', text: 'Explain what happens, step by step, when a browser opens an HTTPS page, aimed at a second-year student.' },
      { title: 'Big O', text: 'Explain Big O notation with simple examples for O(1), O(n) and O(n^2), aimed at a first-year student.' },
      { title: 'Database indexes', text: 'Explain how a database index speeds up a query and what it costs, using a library catalogue as an analogy.' },
      { title: 'Git rebase vs merge', text: 'Explain the difference between git merge and git rebase, when to use each, and the main risk of rebasing shared branches.' },
    ],
  },
  {
    id: 'architecture', label: 'Software architecture', icon: 'network', taskType: 'coding',
    examples: [
      { title: 'URL shortener', text: 'Design a URL shortening service that handles 100 million links. Cover data model, ID generation, caching, and failure modes.' },
      { title: 'Monolith or services', text: 'We are a team of five building a SaaS product. Should we start with a monolith or microservices? Justify the choice.' },
      { title: 'Real-time chat', text: 'Outline the architecture for a real-time chat feature with message history, read receipts, and offline delivery.' },
      { title: 'Notification system', text: 'Design a notification system that sends email, SMS and push messages to ten million users, covering queues, retries, rate limits and user preferences.' },
      { title: 'Database choice', text: 'We are designing an app with heavy reads, occasional writes and a need for full-text search. Recommend a database setup and explain the trade-offs.' },
      { title: 'Zero-downtime deploy', text: 'Describe how to deploy a new version of a web service with no downtime, including database migrations and how to roll back safely.' },
    ],
  },
  {
    id: 'multimodal', label: 'Multimodal', icon: 'image', taskType: 'image-generation',
    examples: [
      { title: 'Image prompt', text: 'Generate an illustration of a compass whose needle points to a glowing network of nodes, in a clean flat style.' },
      { title: 'Presentation outline', text: 'Create a ten-slide presentation outline for a capstone project on AI model routing, with speaker notes for each slide.' },
      { title: 'Short video concept', text: 'Create a 20-second product video concept explaining how a query is routed to the best AI model.' },
      { title: 'Logo concept', text: 'Generate a logo concept for a student-run recycling initiative called GreenLoop, using a simple circular shape and two colours.' },
      { title: 'Infographic', text: 'Design an infographic that explains the water cycle for ten-year-olds, with a short caption for each stage.' },
      { title: 'Narrated explainer', text: 'Create a 30-second narrated script and a shot list for an explainer video about password safety for first-year students.' },
    ],
  },
];
