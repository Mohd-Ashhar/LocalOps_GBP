# The blind set

120 reviews that are meant to be unlike the examples: other words, high ratings with a serious problem inside, praise that uses alarming words, and Hindi, Kannada, Tamil and Telugu in their own letters and in Latin letters.

- **Who wrote it:** Claude, which also wrote most of the rules. It knew the rules, so the texts can share their blind spots. Nobody at Passionfruit has checked the labels.
- **When:** the texts and labels were committed before the system had read any of them.
- **Labels** follow the same guide as the [challenge set](../challenge/LABELLING.md).
- **The first run did not finish.** It read 115 reviews and then reached the spending limit. `first_115.json` keeps those answers: 114 are right. B-116 to B-120 are still unread.
- **The first complete score** will be kept in `first_contact.json` and never replaced. Later runs only show whether a change broke something.

Run it with `uv run localops evaluate --suite blind`.
