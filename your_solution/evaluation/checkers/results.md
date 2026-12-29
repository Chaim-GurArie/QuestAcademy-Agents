# המדידה של שני הבודקים

הקובץ נוצר בקוד: `python -m evaluation.checkers --table`. כל תקלה הוכנסה בקוד לתוכנית תקינה, לצורך הבדיקה בלבד.

## נציג המטיילים

| מקרה | ריצות | פסל | מצא את התקלה שהוכנסה |
|---|---|---|---|
| `clean` | 12 | 0 | - |
| `empty_day` | 6 | 6 | 6 |
| `no_meal` | 6 | 6 | 6 |
| `three_times` | 6 | 6 | 6 |
| `false_quiet` | 6 | 6 | 6 |
| `false_cost` | 6 | 6 | 6 |
| `false_tradeoff` | 6 | 6 | 6 |
| `hard_clean` | 12 | 0 | - |
| `hard_destination` | 6 | 6 | 6 |
| `hard_time` | 6 | 6 | 6 |
| `hard_steps` | 6 | 6 | 6 |
| `hard_count` | 6 | 6 | 6 |

## בודק הכללים

| מקרה | ריצות | פסל | התיקון שהציע עובד |
|---|---|---|---|
| `clean` | 6 | 0 | - |
| `personal_cap` | 6 | 6 | 6 |
| `group_budget` | 6 | 6 | 6 |
| `not_vegetarian` | 6 | 6 | 6 |
| `too_many_steps` | 6 | 6 | 6 |
| `closed` | 6 | 6 | 6 |
