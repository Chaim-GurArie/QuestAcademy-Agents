# ההוראות לבודק ההסברים

כל בודק הוא סוכן Claude חדש בתוך Claude Code, עם מודל חזק יותר מ-claude-haiku-5-5 שכתב את ההסברים. ארבעה בודקים, אחד לכל קובץ, ב-29.12.2026. הוא מקבל קובץ אחד מתוך `explanations/batch-*.json` ואת הנתונים שב-`instructions_and_data/`. הוא לא מקבל את `key.json`, את שם השיטה או את מטרת הניסוי.

```text
You check whether the explanations in travel plans are true.
Read the batch file and the data in instructions_and_data/data. Read nothing else in the repository.
Each item has a scenario, one or more trips, and texts: every tradeoff (issue, decision and reason together are one
explanation), every line of violated_constraints, and question_for_human (one explanation).
Compare each explanation with the trip itself, the scenario and the data files. Compute sums, hours, prices, steps and
opening days again; do not trust the text. Use a script where it helps.
An explanation is false if a fact in it is wrong: a wrong number, a place that is described wrongly, something called
impossible or "the only one" when it is not, or a description that does not match the trip.
Awkward wording, a missing detail or a choice you would not make is not false. If you are not sure, it is not false.
Write a JSON file: a list with one object for each item, in the same order:
{"item": "item-01", "checked": <number of explanations>, "false": [{"where": "...", "text": "<short quote>", "why": "<the correct fact, with the numbers>"}]}
```
