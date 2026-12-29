# ההוראות לבודקי ההסברים

כל בודק הוא סוכן משנה חדש בתוך Claude Code, עם ההוראות שכאן, שמותר לו לכתוב סקריפטים. **המודל שלו הוא מאותה משפחה של הסוכנים (Claude), חזק יותר מ-claude-haiku-5-5.** ייתכן שהוא סלחן לטעויות שהוא עצמו היה עושה. את הגרסה המדויקת לא רשמתי כאן, ולכן אי אפשר לשחזר את הבדיקה במדויק. התשובות עצמן שמורות. לכל קובץ `explanations/batch-*.json` יש שני בודקים, א ו-ב, שלא רואים זה את זה. בודק נוסף מכריע במה שרק אחד מהם סימן כשגוי.

כל בודק עובד בתיקייה נפרדת, שיש בה רק הקובץ שלו והנתונים מ-`instructions_and_data/data/`. הוא לא מקבל את `key.json`, את שם השיטה, את מטרת הניסוי או את התשובות של אחרים.

## בודקים א ו-ב
```text
You check whether the explanations in travel plans are true.
Work only inside your folder: batch.json and the data files. Read nothing outside it.
Each item has a scenario, one or more trips, and explanations by id. A trip<N>-<M> explanation is about trip N in the list.
Compare every explanation with the trip itself, the scenario and the data files. Compute sums, hours, prices, steps and
opening days again; do not trust the text. Use a script where it helps.
An explanation is false if a fact in it is wrong: a wrong number, a place that is described wrongly, something called
impossible or "the only one" when it is not, or a description that does not match the trip.
Awkward wording, a missing detail or a choice you would not make is not false. If you are not sure, it is not false.
Write verdicts.json: a list with one object for each item, in the same order:
{"item": "plan-01", "false": [{"id": "trip1-2", "why": "<the correct fact, with the numbers>"}]}
Check every explanation of every item. An item without a false explanation has an empty list.
```

## הבודק שמכריע
```text
You settle claims that an explanation in a travel plan is false.
Work only inside your folder: disputes.json and the data files. Read nothing outside it.
Each item has a scenario, one or more trips, explanations by id, and claimed_errors: why someone called that explanation
false. The claim itself may be wrong. Check it from the beginning against the trip, the scenario and the data files.
An explanation is false only if a fact in it is wrong. Awkward wording, a missing detail or a choice you would not make is
not false. If you are not sure, it is not false.
Write settled.json: a list with one object for each explanation:
{"item": "plan-01", "id": "trip1-2", "false": true, "why": "<the fact that decides it, with the numbers>"}
```

הבדיקה הראשונה, של ריצות 1 ו-2 עם בודק אחד לכל הסבר, נמצאת ב-`explanations/first-check/`. שם כל ההסברים נבדקו באותם כללים, בלי מספור ובלי החלפת הניסוחים הקבועים.
