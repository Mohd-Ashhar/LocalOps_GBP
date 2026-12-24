# Connecting the real Google API

**Today, publishing is simulated.** The code has no Google client, and a test fails if any module imports one. This page is a plan. Nothing in it has been built or tried against Google.

These details come from Google's reference pages, read in December 2026. Check them again before building.

## What exists already

| Part | State |
|---|---|
| The exact request for each approved item, shown on its page | Built. Checked against Google's reference pages, not against Google |
| Approval and publishing as two separate actions | Built and tested |
| A record per publish, with the version that was approved | Built and tested, as `publish_jobs` |
| A last check of facts and dates just before publishing | Built and tested |
| Sending the request, sign-in with Google, reading the answer | Not built |

## Access

Apply through the Business Profile API contact form ("Application for Basic API Access"). Google asks for a verified profile that has been active for 60 days or more. A quota of 0 requests per minute means not approved, and 300 means approved. Sign-in is OAuth with the scope `https://www.googleapis.com/auth/business.manage`, given by an owner or manager of each client's profiles.

## Requests

| Approved item | Request |
|---|---|
| Review reply | `PUT mybusiness.googleapis.com/v4/{review}/reply` with `comment`. Verified listings only, at most 4096 bytes |
| Post | `POST mybusiness.googleapis.com/v4/{location}/localPosts` |
| Listing change | `PATCH mybusinessbusinessinformation.googleapis.com/v1/{location}?updateMask=...` |
| New listing | `POST .../v1/{account}/locations?requestId=...`, then verification |
| Duplicate listing, new photos | Done by a person in Business Profile Manager |

## What to build

1. A table that links our location IDs to Google's account and location IDs. The source data does not have them.
2. Encrypted storage for each client's refresh token.
3. A real publisher behind the same function that now records the request. It should use the publish job's ID as its own guard against sending twice, retry only errors that are safe to retry, and store Google's answer.
4. `validateOnly=true` on listing changes first, so Google's objections appear before anything changes.
5. A daily read of listings and reviews to replace the snapshot, and to confirm that published changes are live. Google can also change listings itself.
6. A switch per client, off by default.

## Before the first real request

- Google has approved the API access, and the client has agreed in writing that LocalOps may publish for them.
- Someone has tried every request type on a test profile, including a refused one and one that is sent twice.
- Publishing can be switched off for one client and for everyone, without a deployment.
- The escalation rules have been agreed with the client, because a published reply is public at once.
