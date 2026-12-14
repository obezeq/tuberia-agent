# Decision records

Each record says what the situation was, what was decided and what it costs. The first eight were written on 13 December 2026, while the project was being built, and the others on 14 December. A decision that changes gets a new record, and the old one links to it.

| Record | Decision |
| --- | --- |
| [0001](0001-separate-repository-over-mcp.md) | Build the agent in its own repository and reach TuberIA only over MCP |
| [0002](0002-one-contract-two-servers.md) | Use one contract and one client for the snapshot and for a live server |
| [0003](0003-exact-search-without-a-vector-database.md) | Compare every vector, without a vector database |
| [0004](0004-decision-model-as-judge.md) | Judge claims with a decision model, and refuse when it does not answer |
| [0005](0005-approval-outside-the-agent.md) | Keep approval in code that the agent can not reach |
| [0006](0006-deep-agents.md) | Build on Deep Agents, with most of it switched off |
| [0007](0007-streamlit-community-cloud.md) | Host the web app on Streamlit Community Cloud |
| [0008](0008-what-was-left-out.md) | What was left out of the first version |
| [0009](0009-a-visitors-own-account-with-a-read-only-key.md) | Let a visitor connect their own account with a read-only key, until there is OAuth |
| [0010](0010-proposals-confirmed-outside-the-agent.md) | The agent only proposes a change to an account, and a person confirms it outside the agent |
| [0011](0011-a-change-is-sent-once-and-read-back.md) | Send a change once, and read the account when the answer is not clear |
| [0012](0012-one-agent-and-one-skill.md) | Keep one agent and one skill, and let tool descriptions route the request |
