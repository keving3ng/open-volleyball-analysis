# Models: improve them one labelled video at a time

Every model (rallies, players, court, touches, outcomes, touch types) improves the same way:

1. A person labels video N in the editor, by correcting the current model's output.
2. Score the current model on video N **before** changing anything. This is the honest number: report it.
3. Tune on videos 1 to N. Keep a change only if no labelled video gets worse, and never if it drops a real rally.
4. Re-run the tuned model on video N+1 only, so it is ready for the next label pass.

Rules that follow from this:

- Never tune on a video that has no labels. Never invent labels, and never treat model output as labels.
- If a ticket needs labels that do not exist yet, build the tool, the label format and the scoring first,
  test them on synthetic data, then stop and say exactly which video needs labelling and how.
- A missed rally is worse than a false clip. Up to 10% extra dead time is fine. Failed serves are rallies.
  Clip ends may be loose.
- Courts are not always regulation size and the camera can be moved or knocked over mid-game: never
  hard-code court dimensions, and never assume a calibration holds for a whole video.
