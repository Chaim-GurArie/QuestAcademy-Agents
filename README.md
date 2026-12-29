# The Trip Quest: צוות סוכני AI שמתכנן טיול

בניתי צוות של חמישה סוכנים שמתכנן טיול של 5 ימים לחמישה אנשים. שני סוכנים מתכננים, שניים בודקים ורשאים לפסול, וסוכן הנסיעות מנהל. כשאי אפשר לעמוד בכל האילוצים, הצוות מציג חלופות מלאות ושואל את נועה.

**כלים:** Python, ומודל שפה דרך API בפורמט של OpenAI. המודל מציע ומנמק, והקוד בודק עלויות ואילוצים.

**איך מריצים** (Python 3.9 ומעלה):
```bash
cd your_solution/yourProjectCode
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
cp .env.example .env     # ממלאים מודל, כתובת ומפתח
python run_team.py
```

<!-- start:outputs -->
| תרחיש | סטטוס | עלות (ש"ח) | תקציב (ש"ח) | סבבים | `validate.py` | פסילות |
| --- | --- | --- | --- | --- | --- | --- |
| [s1: יוצאים לדרך](your_solution/outputs/trip_plan_s1.md) | `feasible` | 20,160 | 38,000 | 1 | עבר, עם הערה שלא הייתה פסילה | 0 |
| [s2: סוף שבוע עמוס](your_solution/outputs/trip_plan_s2.md) | `feasible` | 17,465 | 17,500 | 3 | עבר | 2 |
| [s3: האותיות הקטנות](your_solution/outputs/trip_plan_s3.md) | `feasible` | 20,155 | 30,000 | 2 | עבר | 1 |
| [s4: דרישות ההנהלה](your_solution/outputs/trip_plan_s4.md) | `infeasible`, 3 חלופות | לונדון 25,110, אילת 16,955, אתונה בלי יעל 16,085 | 17,000 | 3 | עבר | 4 |
<!-- end:outputs -->

**האם הצוות טוב יותר מסוכן יחיד?** בדקתי חמש שיטות עם אותו מודל, על שישה תרחישים, עם תכנון שנשמר לפני הריצות ובדיקה עיוורת של ההסברים.
- **מול הסוכן היחיד של שלב 1, כן:** פחות ימים בלי ארוחה, פחות הסברים שגויים, ואף ריצה של הצוות לא נכשלה בבודק הרשמי.
- **מול סוכן יחיד עם אותם נתונים ובדיקות בקוד, היתרון קטן:** הצוות אמין יותר, אבל לא מתכנן טיול טוב יותר, ולא הוכחתי שההסברים שלו נכונים יותר. הוא גם יקר יותר: בממוצע פי 17 קריאות למודל מהסוכן של שלב 1.

[ההשוואה המלאה, המספרים והמגבלות](your_solution/comparison.md).

הרצתי את התוצרים עם claude-haiku-5-5 דרך Claude Code במחשב שלי, בסקריפט זמני שלא נמצא בריפו. הקוד עצמו עובד רק דרך API. [ההסבר המלא](your_solution/yourProjectCode/README.md#הריצות-שהוגשו). הרצה חוזרת תיתן טיול אחר, כי מודל לא עונה אותו דבר פעמיים.

**מה יש כאן:** [שלב 1: סוכן יחיד וכשלים](your_solution/stage1-single-agent/) · [שלב 2: תכנון הצוות](your_solution/stage2-team-design/) · [שלב 3: כל סוכן לבד](your_solution/stage3-agents/) · [שלב 4: סוכן הנסיעות](your_solution/stage4-travel-agent/) · [התוצרים](your_solution/outputs/) · [הקוד](your_solution/yourProjectCode/README.md) · [השוואה לסוכן היחיד ומגבלות](your_solution/comparison.md)

© החומרים ב-`instructions_and_data/` הם קניינה של Place IL, ולא שיניתי אותם.
