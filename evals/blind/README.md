# The blind set

120 reviews that are meant to be unlike the examples: other words, high ratings with a serious problem inside, praise that uses alarming words, and Hindi, Kannada, Tamil and Telugu in their own letters and in Latin letters.

- **Who wrote it:** Claude, which also wrote most of the rules. It knew the rules, so the texts can share their blind spots. Nobody at Passionfruit has checked the labels.
- **When:** the texts and labels were committed before the system had read any of them.
- **Labels** follow the same guide as the [challenge set](../challenge/LABELLING.md).
- **The first score** is kept in `first_contact.json` and never replaced. Later runs only show whether a change broke something.

Run it with `uv run localops evaluate --suite blind`.
