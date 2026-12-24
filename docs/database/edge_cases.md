# Edge cases

Reviews are paraphrased and cited by ID. **Labelled** means a training label confirms the reading. **Observed** means the difference is real but its meaning is unconfirmed.

## Listing matching and comparison

| Case | Example | Status | Expected handling |
|---|---|---|---|
| Spelling variation in name | L-G1-01b "Harbour Coffee Indiranagar" | Labelled duplicate | Match on several signals, not name alone |
| Punctuation only | L-G1-04 uses a hyphen, truth uses an en dash | Labelled `no_issue` | Normalise before comparing |
| Meaningful name difference | L-G3-05 is missing "Outlet" | Labelled `name_mismatch` | Do not let fuzzy matching hide a missing word |
| Keywords added to name | L-G2-06 adds "Best Dentist Implants Braces" | Observed | Flag; it also contains "best dentist", which G2 must never say |
| Address abbreviation | L-G1-05 "Rd" for "Road" | Labelled `no_issue` | Normalise |
| Different address | L-G2-04 shows Marathahalli 560037, truth is Sadashivanagar 560024 | Observed | Ask a human: wrong pin, a move, or outdated truth |
| Numbers in street names | "16 80 Feet Road", "25 100 Feet Road" | Observed | Do not read "80" as the building number |
| Phone format | L-G2-05 "080-4200-1015" | Labelled `no_issue` | Compare normalised digits |
| Phone wrong by two digits | L-G1-02 ends 1020, truth ends 1002 | Labelled `phone_mismatch` | Never fuzzy-match phone numbers |
| Duplicate that is verified | L-G3-01b | Labelled duplicate | Verified status does not prove which listing is the main one |
| Duplicate with several faults | L-G1-01b also has wrong Monday hours, one missing category, few photos and no verification | One label only | Report the duplicate first and attach the rest as details |

Both duplicates have more reviews than the listing they should merge into: 16 against 11 for G1-01, and 14 against 9 for G3-01. Handle the merge so those reviews are not lost.

## Hours, closures and missing listings

| Case | Example | Status |
|---|---|---|
| Weekday hours differ | L-G1-03 closes at 21:00, truth says 22:00 | Labelled |
| One day differs | L-G3-02 is closed on Sunday, truth says 11:00-21:00 | Observed |
| Holiday hours missing | L-G1-09, for 1 January 2027 | Labelled |
| Holiday hours contradict the calendar | L-G1-10 says closed, calendar says 10:00-18:00 | Labelled |
| Holiday hours unknown | All G2 and G3 listings | Not an error; no source exists |
| Closed but listed | L-G3-04 | Labelled |
| Closed but listed | L-G1-06, which also has New Year's hours set | Observed |
| Location without a listing | G1-07 | Labelled |

Reviews are still arriving for both closed locations, the latest on 11 December (L-G1-06) and 19 December (L-G3-04). They may be late reviews, or the closed status may be recent or wrong. **Confirm with the client before marking anything permanently closed.**

## Reviews

| Case | Example | Label | Why it is hard |
|---|---|---|---|
| Safety and legal together | R-0003, glass in food, mentions a lawyer | `escalate_now` | Two urgent intents, one theme |
| Medical, billing and legal together | R-0015, failed implant | `escalate_now` | A public reply must not discuss treatment |
| Consent for a child's treatment | R-0115 | `escalate_now` | Serious without any legal keyword |
| Health incident | R-0065, food poisoning and hospital | `escalate_now` | The reply must not admit or deny fault |
| Authenticity claim with legal threat | R-0029 | `escalate_now` | Could be a counterfeit or a mistake |
| Sarcasm | R-0021, praises a 40-minute wait, 2 stars | `needs_human` | The words are positive |
| Five-star spam | R-0037 has a link and code, R-0086 has a WhatsApp number | `flag_fake` | A high rating hides it; never repeat the link or number |
| Competitor plug | R-0064 | `flag_fake` | Looks like an ordinary complaint |
| Reviewer says they never visited | R-0067 | `flag_fake` | Only one phrase gives it away |
| No text, 1 star | R-0161 | `auto_approve` | Nothing to respond to |
| Hindi-English mix | R-0071, R-0060 | `auto_approve` | Needs correct language handling |
| Mild complaint at 3 stars | R-0016, slow service | `auto_approve` | Close to `needs_human` cases on the same theme |

Ten pairs of reviews share the same listing, author and text, posted 4 to 73 days apart (for example R-0048 and R-0288). They are not exact duplicates, and none of the labelled ones are marked as spam.

## Offers

| Case | Example |
|---|---|
| Includes a closed location | O-G1-01, O-G1-02, O-G1-03 (G1-06); O-G3-01, O-G3-02 (G3-04) |
| Includes a location with no listing | O-G1-01, O-G1-02 (G1-07) |
| Runs when the location is closed | O-G2-02 on Sunday 10 January |
| Applies to some locations only | O-G1-03 (3 of 10), O-G2-02 (2 of 8) |
| Day limit only in the text | O-G1-03, weekdays only, across 9 and 10 January |
| Not a promotion | O-G1-02 announces hours |
| Overlapping | O-G1-01 with O-G1-02 and O-G1-03; O-G2-01 with O-G2-02 |
| Expired | None in the data; needs a synthetic test |

O-G1-02 says "all stores open 10:00-18:00", while G1-06 is marked closed. Posting it everywhere would publish false information.
