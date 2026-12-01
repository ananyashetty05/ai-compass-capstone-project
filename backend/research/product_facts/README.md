# Official product facts

Read on 2026-12-01 for the 37 approved products. The data is in [product_facts.json](../../app/data/product_facts.json): 83 facts, each with the exact
text from an official page and its URL. Re-check them against the live pages with `python research/product_facts/verify.py` from `backend/`.
Pages change, so run it before relying on the figures. The router treats a price class older than 90 days as stale.

## What affects recommendations

| Fact | Router input (unchanged rules) | Coverage |
|---|---|---|
| Access class (free tier, paid, pay as you go) | cost objective, `access_class_v1`, now with a verification date | 28 of 37 |
| Documented restricted data handling | risk objective and the strict-privacy filter | Groq only |

Plan prices, limits and data policies are shown to users. ER-PCR has no input for a subscription price: for products it ranks cost by access class.

**Restricted data handling** was applied only where an official statement says request content is not kept **by default, with no opt-out needed**.
Products that train on content unless the user opts out, or whose statement covers only a middle layer (OpenRouter, Hugging Face routing), were not
marked. This reading of "documented restricted handling" is a judgement the team should confirm.

On the 32 recorded test requests, 4 outcomes changed compared with before these facts: 2 choose a different product (a cost-first logo request now
Nano Banana instead of Firefly; a reliability-and-risk API request now Groq instead of Hugging Face), and 2 keep the choice with a different
decision status.

## Not filled

- **Quality, speed, response time, reliability and safety:** no verified figure exists for any of these products. A model's score is not assigned to a
  product.
- **Perplexity:** its consumer price, help and privacy pages refused automated reading. No fact was saved.
- **Gamma, Firefly, Canva, Lovable (paid prices), DeepSeek (consumer plans), Groq (single plan price):** no readable official plan price.
- **Higgsfield free plan:** present in one read of the official page and missing from three later reads, so the earlier "paid" class was left as it was.
- **Access class without a new quote** (Perplexity, DeepSeek, Canva, Hugging Face, OpenRouter, Higgsfield): the curated value stays, without a date.
- Blank reasons per product are in the `blank` entries of the data file; a field with neither a fact nor a reason was not found on the pages read.

## Needs a decision

**Amazon Q Developer** closed new sign-ups on 15 May 2026; its editor plugins and paid subscriptions end on 30 April 2027. It can still be
recommended, because it is not retired yet and the router has no "closed to new users" state. The card shows the warning.

Gemini prices are the India prices the page served. Prices exclude tax unless the fact says otherwise, and promotional offers can change.
