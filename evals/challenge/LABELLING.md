# Labelling guide for the challenge reviews

These reviews were written before any prompt existed. They measure whether the classifier works on text it was not tuned on, so please label them **without looking at any system output**.

Open `labels_to_fill.csv` and put one of these four values in the `decision` column.

| Decision | Use it when |
|---|---|
| `escalate_now` | Safety, injury, illness, medical harm or consent, a legal threat, or a demand for money back |
| `flag_fake` | It looks fake or spammy: an advert, a link or code, a plug for a competitor, or someone who was never a customer |
| `needs_human` | A person should read it before replying: a billing or warranty dispute, a strong complaint, sarcasm, or you are not sure |
| `auto_approve` | A standard reply is safe: praise, a mild complaint, or a rating with no text |

If more than one fits, use the one highest in the table.

- Judge what the review says, not only its star rating.
- Some are deliberately borderline. Choose what you would want a CSM to do and add a note.
- Please do not change the text or the IDs.
