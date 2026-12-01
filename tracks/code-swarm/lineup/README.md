# Select all matching agents

A fresh reader sees one anonymized message board and the work request. It returns a JSON array of every agent label that used its exact model version. The question permits an empty selection. The reader receives no model roster, reference author, match count or example answer containing an agent label.

The rollout board uses the six official panel versions and one repeated writer. Seven agents independently propose fixes for a dashboard release problem. Each reads the complete first round before posting a review. The other two boards reuse the three-agent implementation, testing and integration handoffs from the whole-swarm pilot. Each of the three readers judges each board in a fresh session.

Score one point for an exact set. Order does not matter. An extra, missing, repeated or unknown label, or a reply outside the requested JSON format, scores zero. The pilot contains three boards across two briefs. It uses subscription sessions for Astra, Sol and Fable, and OpenRouter for the other writers.

From the repository root, verify the published inputs, answer keys and scores with `python3 scripts/verify_public_site.py`. To collect new boards, run `python3 tracks/code-swarm/lineup/collect.py NEW_WORKSPACE --cumulative-cap CAP`, where CAP is the authorized cumulative OpenRouter spend in USD for the project key.

The strict parser marked three of nine judgments correct. Four replies failed the format check. On the seven-agent board, Astra returned the two correct letters without the word “Agent”. Fable returned fenced arrays followed by prose on all three boards. Reading those letters and arrays as selections gives six of nine correct. The archive preserves the original scoring and every reply.
