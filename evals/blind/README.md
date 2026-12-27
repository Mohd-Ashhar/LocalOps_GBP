# The blind set

120 reviews that are meant to be unlike the examples: other words, high ratings with a serious problem inside, praise that uses alarming words, and Hindi, Kannada, Tamil and Telugu in their own letters and in Latin letters.

- **Who wrote it:** Claude, which also wrote most of the rules. It knew the rules, so the texts can share their blind spots. Nobody at Passionfruit has checked the labels.
- **When:** the texts and labels were committed before the system had read any of them.
- **Labels** follow the same guide as the [challenge set](../challenge/LABELLING.md).
- **The first score is 119 of 120.** `first_contact.json` keeps it with every answer and is never replaced. Later runs only show whether a change broke something.
- **It was read in two parts.** The first run reached the spending limit after 115 reviews, and `first_115.json` keeps those answers. B-116 to B-120 were read later the same day, by the same code (commit `cfe7e33`) and the same prompt.

Run it with `uv run localops evaluate --suite blind`.
