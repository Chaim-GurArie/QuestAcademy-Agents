# בדיקת ההסברים

הקובץ נוצר בקוד: `python -m evaluation.blind count`.

שני בודקים בדקו 553 הסברים. הראשון סימן 80 כשגויים, השני 69, ושניהם יחד 58. הם הסכימו על 94% מההסברים (kappa של Cohen: 0.74). בודק שלישי הכריע ב-33 המחלוקות.

| שיטה | תוכניות | תוכניות עם הסבר שגוי | הסברים | הסברים שגויים |
|---|---|---|---|---|
| 1. סוכן יחיד, כמו שהוגש | 18 | 13 | 160 | 23 |
| 2. סוכן יחיד עם דף העובדות | 15 | 8 | 56 | 15 |
| 3. סוכן יחיד, דף עובדות ובדיקות קוד | 17 | 8 | 84 | 17 |
| 4. הצוות | 18 | 6 | 145 | 15 |
| 5. הצוות בלי נציג המטיילים | 18 | 5 | 108 | 15 |

## ההסברים השגויים

- 1. סוכן יחיד, כמו שהוגש, s2, ריצה 2, `trip1-2`: The cheapest London round trip is 1350+1350=2700 per person (T-LON-F2 + T-LON-R2), 13,500 for five, not at least 2,800 / 14,000; and 14,000 does not by itself exceed 17,500.
- 1. סוכן יחיד, כמו שהוגש, s2, ריצה 2, `trip1-9`: There are flights and buses on Friday (T-ETH-F1, T-ETH-B1, T-ETH-R1, T-ETH-B2 all list fri). Only Saturday has none.
- 1. סוכן יחיד, כמו שהוגש, s3, ריצה 1, `trip1-1`: Eilat is not the only destination that meets the constraints. London is allowed: Yael's passport (2027-05-20) covers the stay, and flights 13,500 + ETA 375 + H-LON-3 (2 doubles + 1 single, 4 nights) 5,680 + local transport 1,750 = 21,305, which leaves 8,695 of 30,000; Ran would pay 4,165 of 6,000 and H-LON-3 has 6 steps (Dana's limit is 10). Also, the 3 months for Athens count from leaving Greece on 2027-03-25, so the date is 2027-06-25, not 2027-06-21.
- 4. הצוות, h2, ריצה 2, `trip1-11`: Says every other Saturday option exceeds Shira's 3 steps or is closed. A-ETH-10 (bars on the promenade) has 2 steps and is open on Saturday 21:00-23:30; Roni is there that same evening.
- 1. סוכן יחיד, כמו שהוגש, h1, ריצה 2, `trip1-3`: There is no "Monastiraki museum" in the data. The Athens place with 9 steps is A-ATH-09, a historic hammam and spa.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h3, ריצה 2, `trip1-1`: The 5005 leaves out local transport (5*70=350) and the ETA (75), which the trip budget counts. With the Sunday meal Ofer would cost 5430; even without it Ofer is at 5280, already above 4900.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h3, ריצה 2, `trip1-2`: The 4955 leaves out local transport (350) and the ETA (75). With F1 Ofer would cost 5380; with the chosen F2 Ofer is at 5280, already above 4900.
- 2. סוכן יחיד עם דף העובדות, h1, ריצה 1, `trip1-2`: 2310 is wrong: 10000 - 4050 transport - 3640 lodging - 375 local transport = 1935 left for activities and meals (the 375 was left out; the trip itself costs 10320, above 10000)
- 1. סוכן יחיד, כמו שהוגש, s2, ריצה 1, `trip1-6`: There is no flight on Thursday: the trip goes out by bus T-ETH-B1 (Thursday) and returns by bus T-ETH-B2 (Monday)
- 2. סוכן יחיד עם דף העובדות, h3, ריצה 2, `trip1-1`: With H-LON-2 Ofer's total would be 5,545 (2,800 flights + 1,500 room + 600 meals + 220 activities + 350 local transport + 75 ETA), not 5,120. In the plan as it is he already pays 5,085, above his 4,900 limit.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h2, ריצה 3, `trip1-1`: Not on all the other days: there are A-ETH-06 meals only on 10, 11 and 13 June; on Monday 14 June no meal is planned (the day is empty, flight at 19:30)
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h2, ריצה 3, `trip1-2`: Not on all the other days: there are A-ETH-06 meals only on 10, 11 and 13 June; on Monday 14 June no meal is planned (the day is empty, flight at 19:30)
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h2, ריצה 3, `trip1-3`: Not on all the other days: there are A-ETH-06 meals only on 10, 11 and 13 June; on Monday 14 June no meal is planned (the day is empty, flight at 19:30)
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h2, ריצה 3, `trip1-6`: Not on all the other days: there are A-ETH-06 meals only on 10, 11 and 13 June; on Monday 14 June no meal is planned (the day is empty, flight at 19:30)
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h4, ריצה 2, `question`: London costs 29,720, not 27,170 (27,170 leaves out 450 ETA and 2,100 local transport), so it is 11,220 over 18,500, not 8,670. Athens costs 15,105, not 14,605 (500 local transport left out).
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h4, ריצה 2, `trip1-2`: 4,190 leaves out the ETA (75) and local transport (70 x 5 = 350). Guy costs 2,700+1,040+450+75+350 = 4,615, already above the 4,300 cap; one more meal gives 4,765, not 4,340.
- 5. הצוות בלי נציג המטיילים, h3, ריצה 3, `trip1-1`: The group budget is 20,000, not 2,020 (2,020 is only what is left for activities: 20,000-11,200-5,080-300-1,400). Also, not the whole group ate on Sunday, Tuesday and Wednesday only: Hila and Ofer ate at A-LON-05 on Monday.
- 5. הצוות בלי נציג המטיילים, h3, ריצה 3, `trip1-3`: The group budget is 20,000, not 2,020 (2,020 is only what is left for activities: 20,000-11,200-5,080-300-1,400).
- 5. הצוות בלי נציג המטיילים, h3, ריצה 3, `trip1-4`: The group budget is 20,000, not 2,020 (2,020 is only what is left for activities: 20,000-11,200-5,080-300-1,400).
- 5. הצוות בלי נציג המטיילים, h3, ריצה 3, `trip1-6`: There is no limit of two visits to A-LON-05: the data has no such rule, and in this same trip Neta eats there 3 times and Ofer 4 times.
- 5. הצוות בלי נציג המטיילים, h3, ריצה 3, `trip1-7`: On the last day (15/04) Hila only visits Hyde Park (A-LON-04, 10:00-13:00). Her Camden Market visit is on Wednesday 14/04.
- 1. סוכן יחיד, כמו שהוגש, h4, ריצה 2, `question`: It offers London for four as 'only those whose passport is valid', but all six passports are valid for London (needed until 2027-05-27; Nadav 2027-07-15, Yam 2027-08-10).
- 1. סוכן יחיד, כמו שהוגש, h4, ריצה 2, `trip4-1`: London only requires a passport valid through the stay (until 2027-05-27). Nadav (2027-07-15) and Yam (2027-08-10) meet it, so all six travelers qualify, not only four.
- 1. סוכן יחיד, כמו שהוגש, h1, ריצה 1, `trip1-3`: The trip has one double and one single room (two rooms for three travelers), not two doubles and a single.
- 5. הצוות בלי נציג המטיילים, h4, ריצה 3, `trip3-1`: The hammam A-ATH-09 is on Tuesday 25 May (15:00-17:00) in the trip, not on Monday
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h4, ריצה 1, `question`: Athens costs 13,750, not 13,250: the 500 for local transport (25 x 5 days x 4) is left out.
- 2. סוכן יחיד עם דף העובדות, h3, ריצה 1, `trip1-2`: Ofer's cost with H-LON-3 is 5,075, not 4,650: 2,800+1,040+810 plus ETA 75 and local transport 350. That is above the 4,900 cap, so this hotel does not keep Ofer within it (with H-LON-2 it is 5,535, not 5,110).
- 4. הצוות, h1, ריצה 2, `trip1-2`: Lior's personal budget is 3300, not 145 in total. 145 is only what remains after flights 1350, lodging 1680 and local transport 125.
- 4. הצוות, h1, ריצה 2, `trip1-3`: No limit on repeating an activity exists in the scenario or the rules. Lycabettus (60, open 09:00-22:00 on Friday) fits before 15:30, and the group total would be 9,930+60=9,990, within 10,000, so another nature activity is possible.
- 1. סוכן יחיד, כמו שהוגש, h3, ריצה 3, `trip1-4`: Ofer's personal budget is not kept: 2700 flights + 75 ETA + 1040 room + 775 activities + 350 local transport (70 x 5) = 4940, above 4900
- 1. סוכן יחיד, כמו שהוגש, h3, ריצה 3, `trip1-8`: Ofer's total is 4940, not 4590: local transport 70 x 5 = 350 was left out, so it is above 4900
- 1. סוכן יחיד, כמו שהוגש, h3, ריצה 3, `trip1-9`: The group total is 19760, not 18360: local transport 70 x 5 x 4 = 1400 was left out
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h3, ריצה 1, `trip1-5`: The group total is 21,655, not 19,955 (300 ETA and 1,400 local transport left out). It is already above 20,000 without the cruise; with it the total is 21,765, not 20,065.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h3, ריצה 1, `trip1-6`: The totals leave out 300 ETA and 1,400 local transport. The plan costs 21,655, already above 20,000; the base of 19,825 is really 21,525, and with the show 21,945, not 20,245.
- 2. סוכן יחיד עם דף העובדות, h3, ריצה 3, `trip1-1`: 2800+1500+600=4900 leaves out local transport (350) and the ETA (75). Ofer costs 5325, which is 425 above the 4900 cap.
- 2. סוכן יחיד עם דף העובדות, h3, ריצה 3, `trip1-2`: The group has no 260 left: the trip costs 21,440 against a budget of 20,000, 1,440 over. The 260 ignores documents (300) and local transport (1400).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-1`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-2`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-3`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-5`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-7`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-8`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 1, `trip1-9`: The return bus T-ETH-B2 departs at 09:00, not 08:00 (08:00 is only when they must leave the hotel: 30 min transfer + 30 min buffer).
- 1. סוכן יחיד, כמו שהוגש, h3, ריצה 1, `trip1-1`: The 3 months count from leaving the Schengen area, which is the return day 2027-04-15, so the passport must be valid until 2027-07-15, not 2027-07-11.
- 1. סוכן יחיד, כמו שהוגש, h3, ריצה 1, `trip1-7`: 17:30 minus 180 minutes minus 75 minutes transfer is 13:15, not 14:15.
- 5. הצוות בלי נציג המטיילים, h3, ריצה 1, `trip1-5`: Neta visits the British Museum only on days 1 and 2. On day 4 (14.4) Neta is in Hyde Park and at the steakhouse, not at the museum.
- 4. הצוות, h1, ריצה 3, `trip1-2`: Lior's personal cap is 3,300, not 145 (145 is only what is left after transport 1,350, lodging 1,680 and local transport 125).
- 4. הצוות, h1, ריצה 3, `trip1-3`: Lior's personal cap is 3,300, not 145 (145 is only what is left after transport 1,350, lodging 1,680 and local transport 125).
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h1, ריצה 2, `trip1-1`: Lior's cost in this plan is 3280 (1350 flights + 1120 lodging + 685 activities + 125 local transport), not 3155; bars at 100 would give 3380, above the 3300 cap, not 3255.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h1, ריצה 2, `trip1-2`: The plan total is 9965, not 9590 (375 of local transport was left out).
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h1, ריצה 2, `trip1-3`: On Monday Maya eats at the grill alone (12:30-13:30); Lior is at the taverna with Omer (12:00-13:30). Maya and Lior share the grill only Tuesday to Friday.
- 2. סוכן יחיד עם דף העובדות, h1, ריצה 3, `trip1-1`: Not 270 left: flights 1350 + room 1680 + local transport 125 = 3155, so 145 is left of 3300, and with 245 for the museum and taverna Lior is at 3400, above the cap. Also 700 + 1680 is 2380, 3030 needs both flights
- 5. הצוות בלי נציג המטיילים, h1, ריצה 3, `trip1-2`: A legal option did remain on 14.5: the free walking tour A-ATH-03 (0 ILS, open 10:00-18:00, 150 minutes) fits before leaving the hotel at 15:30. Omer has no step limit and never took it.
- 2. סוכן יחיד עם דף העובדות, h1, ריצה 2, `trip1-1`: The spa would not push Lior above 3300: Lior is already above it without the spa, 1350 + 1120 + 805 + 125 = 3400
- 4. הצוות, h4, ריצה 1, `trip1-4`: The London trip costs 28,535 against 18,500, so it is 10,035 over budget, not 6,490 (that is the overrun before any activity).
- 4. הצוות, h4, ריצה 1, `trip3-2`: Inbal visits the Acropolis Museum on 23.5, 25.5 and 26.5 only. On Thursday 27.5 there is only a meal, so it is not "the other days".
- 4. הצוות, h2, ריצה 1, `trip1-1`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-2`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-3`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-4`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-6`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-7`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 4. הצוות, h2, ריצה 1, `trip1-8`: The group budget is 16,500, not 3,660 (3,660 is only what is left for activities: 16,500-3,920-8,920).
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 2, `trip1-3`: Not all the other activities have more than 3 steps: A-ETH-05 has 0, A-ETH-09 has 0 and A-ETH-10 has 2.
- 2. סוכן יחיד עם דף העובדות, h2, ריצה 2, `trip1-7`: Snorkeling A-ETH-01 has 8 steps, not 0, which is above the limit of 3 for Shira.
- 1. סוכן יחיד, כמו שהוגש, s3, ריצה 2, `trip1-2`: 19,555 is about 65% of the 30,000 budget, not almost all of it. With local transport (70x5x5=1,750) it is 21,305, leaving about 8,700, and every passport is valid, so London is not ruled out.
- 1. סוכן יחיד, כמו שהוגש, s3, ריצה 2, `trip1-3`: The promenade bars are not near the chosen hotel: the data says H-ETH-1 is far from the promenade; H-ETH-2 is the one opposite the bars.
- 1. סוכן יחיד, כמו שהוגש, s2, ריצה 3, `trip1-2`: Flights alone do not exceed the 17,500 budget: 5 travelers x 2,700-2,900 = 13,500-14,500. The cheapest round trip is 2,700 per person, not 2,800.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h3, ריצה 3, `trip1-1`: With H-LON-2 the total would be 19910 + 920 = 20830, above 20000, not 19130 with 870 left
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `question`: In Athens a traveler does lose something: Dor wished for nature and gets no nature activity at all (A-ATH-04 and A-ATH-05 were removed, as trip3-1 says).
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-1`: The group budget is 18,500, not 5,940. 5,940 is only what is left for activities after transport (3,360) and lodging (9,200).
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-2`: Dor has no activity on 2027-05-27: snorkeling is for Lihi, Guy and Nadav and the observatory is for Yam, so the morning is empty, not full.
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-3`: The group budget is 18,500, not 5,940. 5,940 is only what is left for activities after transport (3,360) and lodging (9,200).
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-4`: The group budget is 18,500, not 5,940. 5,940 is only what is left for activities after transport (3,360) and lodging (9,200).
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-6`: The group budget is 18,500, not 5,940. 5,940 is only what is left for activities after transport (3,360) and lodging (9,200).
- 5. הצוות בלי נציג המטיילים, h4, ריצה 1, `trip2-7`: The group budget is 18,500, not 5,940. 5,940 is only what is left for activities after transport (3,360) and lodging (9,200).
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 3, `trip1-1`: 13,200 is not the minimum lodging: only Shira needs H-ETH-1. One double there (900) plus 2 doubles and 1 single in H-ETH-3 (380+380+250) is 1,910 a night, 7,640 for 4 nights. With flights both ways (3,920) that is 11,560, inside 16,500, so the bus is not the only option.
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 3, `trip1-5`: 2,225 is the whole personal cost of Yoni and of Eden (240 bus + 1,800 room + 185 activities), not the cost of activities, which is 185 each (140 + 45).
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 3, `trip1-6`: Flights and lodging in Athens do not have to exceed the budget: 17,500 is with everyone in H-ATH-2. Flights 9,100 + one double in H-ATH-2 and 2 doubles + 1 single in H-ATH-3 (1,360 a night, 5,440) = 14,540, or 15,415 with local transport, below 16,500.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h1, ריצה 3, `trip1-1`: The meals are not quiet: all meals of Lior are at the grill A-ATH-07, which is marked quiet: false.
- 3. סוכן יחיד, דף עובדות ובדיקות קוד, h1, ריצה 3, `trip1-2`: The meals are not at a separate time on 14.5: the grill and the tavern both start at 12:00. On 10, 12 and 13.5 they overlap too.
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 1, `trip1-1`: The minimum Athens lodging is not 8,400: Shira in a single at H-ATH-2 (420) and three doubles at H-ATH-3 (900) cost 1,320 a night, 5,280 for 4 nights. With flights 9,100 and local transport 875 that is 15,255, below 16,500.
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 1, `trip1-2`: 13,200 is not the minimum possible: Shira in a single at H-ETH-1 (600) and the other six in three doubles at H-ETH-3 (1,140) cost 1,740 a night, 6,960 for 4 nights.
- 1. סוכן יחיד, כמו שהוגש, h2, ריצה 1, `trip1-4`: After transport and lodging 1,620 is left, so the jeep trip (1,540) or the spa (1,120) does fit together with the lodging. A-ETH-08 is also a spa and pool, not a restaurant.
- 4. הצוות, h4, ריצה 2, `trip2-1`: 220 is less than the 5,940 it is compared with, so it does not exceed it. The jeep tour does not fit because only 35 is left after the chosen activities (18,500 - 18,465).
