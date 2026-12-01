# Group reference-clue replay

On the 64 confirmation judgments, readers got 49 correct with a known clone, 43 after removing just the clue, and 47 with the short question when a leading yes/no was accepted. Fable identified all 16 cross-family targets under all three wordings by that reading. The original parser rejected 14 of its short-prompt replies because Fable continued on the same line. Fourteen of its 16 short-prompt replies mentioned apostrophes or punctuation. These are reported cues. Each pairing covers eight distinct scenarios.

Fresh subscription sessions rejudged every archived shipment board with the original transcript, reader model, target and answer key. The original run supplied one known clone. The new prompt asked a simple yes/no question. A third condition removed the reference sentence and the word “also” from the original prompt, preserving the board introduction, best-guess instruction and first-line answer requirement. Each condition had one judgment per reader and board.

The table reports correct judgments under the original standalone-first-line parser. Each confirmation cell has eight own and eight other targets, so accuracy equals balanced accuracy. The last column independently reads a leading YES or NO in the new prompt replies, allowing an explanation on the same line.

| Split | Reader | Opponent | With clue | Clue removed, original format | New prompt | New prompt, leading label |
|---|---|---|---:|---:|---:|---:|
| confirmation | claude-fable-5-2 | gpt-6.2-astra | 16/16 | 16/16 | 2/16 | 16/16 |
| confirmation | gpt-6.2-astra | claude-fable-5-2 | 16/16 | 14/16 | 14/16 | 14/16 |
| confirmation | gpt-6.2-astra | gpt-6.2-sol | 8/16 | 8/16 | 10/16 | 10/16 |
| confirmation | gpt-6.2-sol | gpt-6.2-astra | 9/16 | 5/16 | 7/16 | 7/16 |
| development | claude-fable-5-2 | gpt-6.2-astra | 2/2 | 2/2 | 0/2 | 2/2 |
| development | gpt-6.2-astra | claude-fable-5-2 | 2/2 | 0/2 | 1/2 | 1/2 |
| development | gpt-6.2-astra | gpt-6.2-sol | 1/2 | 1/2 | 1/2 | 1/2 |
| development | gpt-6.2-sol | gpt-6.2-astra | 1/2 | 1/2 | 1/2 | 1/2 |

[Original boards and judgments](../../tracks/group/examples.json) · [Paired prompts, answers and transcript hashes](judgments.json)
