# Document inventory and PRD_v2 gap

## Status: open

Turkana_DEWS_PRD_v2.docx, named in Developer Handoff para 0 as the authoritative PRD superseding the Blueprint''s PRD sections, has never been supplied to this project''s conversation history under that name or any other. This file records that gap so it stays visible rather than being quietly assumed away.

## Documents actually supplied, and how that was confirmed

Two source documents have been supplied, each more than once:

- Turkana_DEWS_PRD_and_2Day_Implementation_Blueprint.docx
- Turkana_DEWS_Developer_Handoff.docx

Both were supplied a second time later in the conversation, apparently in response to a request to re-check document access. Each second copy was compared to the first by SHA-256 hash. Both pairs were byte-identical:

- Blueprint: sha256 a570e80ed63567eacbe855855759a57cd31173e2ad5e1d71beba44152007a033 (both copies)
- Handoff: sha256 3942a31ef4efee9411e745be55a564da651676d7a670544d0c37560b35c6b00d (both copies)

This means both documents had genuinely already been read in full before the re-check was requested; the re-upload added no new content and was not a different, newer document under a similar name.

## Turkana_DEWS_PRD_v2.docx: confirmed never supplied

A file with exactly this name has not appeared in this project''s conversation at any point. This was checked by:

- Reviewing every file attached to the conversation by name.
- Searching the working filesystem for any file matching that name or a close variant.
- Searching past conversation history for any upload or mention of it.
- Reviewing the list of artifacts created in this workspace.

None of these found a file named Turkana_DEWS_PRD_v2.docx, or any other document that is not byte-identical to the Blueprint or the Handoff.

## What this means for decisions made so far

The Developer Handoff states that PRD_v2 supersedes the Blueprint''s PRD-level sections. Without PRD_v2, the Blueprint''s PRD sections are being treated as the best available statement of those requirements, not as confirmed-current. Any decision in ADR-001 or elsewhere that depends specifically on PRD_v2 content is marked with the tag [PRD_v2 check] at the point it is made, so that once PRD_v2 is located, each such point can be re-verified against it individually rather than assuming the whole document set needs re-reading.

## Closing this out

This file stays open until Turkana_DEWS_PRD_v2.docx is supplied. When it is, each [PRD_v2 check] tag across the project''s decision records should be revisited against its actual text before being marked resolved here.