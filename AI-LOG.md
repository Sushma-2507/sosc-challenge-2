Q1 AI tool and model used
For the Repo Health Checker, I used OpenCode with the DeepSeek V4.1 Flash 1214 Free model.

Hugging Face link: https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214
Q2 — Most useful prompt and why it helped
Prompt: Hey Deepseek ,
I am a second year CSE student participated in the SOSC recruitment challenge. I have chosen a Repository Health Checker as your project. As I am a beginner, I need step by step guidance and discuss the problem and possible features before writing code

The most useful prompt was the one where I discussed the project features and asked for step-by-step guidance. It helped me break down the project into smaller stages, understand the purpose of each component, and test the functionality before proceeding to the next stage. This helped me understand the implementation rather than simply generating code using AI.
Q3 — Mistakes made by AI and how they were corrected
AI made a few mistakes during development, including incorrect browser test expectations, misleading initial verdicts for repositories without beginner-friendly issues, and a cache-refresh issue.

When refreshing repository data, the newly fetched information was not replacing the old cached data, causing the AI summary to use outdated information. DeepSeek identified and fixed this issue in collector.py during testing. A regression test was added to verify the correction, and all 207 automated tests passed.
Q4 — Why did you choose this problem statement?
I chose the problem statement because it is related to a field of study that I'm interested in, as it involves data analysis and rule-based scoring. It also gave me an opportunity to understand how repository data can be collected, analysed, and converted into meaningful insights.
Q5 — A decision you made independently
I decided to complete the core application first because the AI bonus was an optional feature. My priority was to build a fully functional and reliable core application before implementing additional features. I planned to implement the AI bonus later if time permitted.