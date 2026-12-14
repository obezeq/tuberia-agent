# 0012. One agent, one skill, and tool descriptions that route

Status: accepted, 14 December 2026

## Context

The agent wrote briefs. Now a request can also end as a list, one summary, moments, a quick answer, a proposal or an explanation. Something has to choose.

| Option | For | Against |
| --- | --- | --- |
| A first model call that sorts the request, then a smaller agent | Each agent sees fewer tools | One more call for every brief, and a wrong choice is hard to repair |
| One skill for each kind of request | Each method has its own text | A lookup is one call, with no method to teach. Reading a skill costs another call |
| **One agent with all the tools** | A wrong first tool returns an error, and the model can try another | More tools to choose from |

## Decision

One agent with 14 tools. A short rule in the system prompt and the description of each tool say when to use it and name its neighbour. When in doubt, it writes a brief.

One skill, `research-brief`: the method to search, read, write, check and repair. The model reads it only for a brief. Safety rules are never only in a skill or a prompt: they are in code.

## Evidence, and its limits

- **Published.** In SkillsBench, tasks with one skill gained 18.0 points, with two or three 19.0, and with four or more 10.1 ([Li et al., v4, 2026](https://arxiv.org/html/2602.12670v4)). The groups were not formed at random and have no intervals, so this does not prove that fewer skills are better. In a test by Vercel on coding tasks, the model did not open the skill in 56% of the cases without an explicit instruction ([January 2026](https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals)). That is why the prompt says to read it. [Anthropic](https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents) advises that tools should not overlap.
- **Measured here**, on 14 December 2026. 48 of 48 attempts chose the right kind of answer. In the 50 attempts at brief tasks the skill was read first every time. Of the 40 attempts that needed no brief, 35 took one model call, 5 took two, and two of those read the skill without need.
- **Not found:** a study of skills in a small research agent like this one, or of this model choosing skills.
- **Not measured here:** the agent without the skill, or with a step that sorts requests. The 24 requests are few, and one project wrote them.

## Consequences

- A lookup usually costs one model call.
- The descriptions are part of the behaviour. Changing one changes `PROMPT_VERSION`, and the evaluation has to run again.
- If requests start to reach the wrong tool, the next thing to try is a first call with only the lookups and a way to start a brief.
- A second skill needs a failure that tools and code can not fix.
