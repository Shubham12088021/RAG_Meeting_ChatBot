// Describe only the state reported by the server. A closed call can still have no audio.
export function meetingProgress(m, bot, hasText, hasSummary, connected) {
  if (!connected && !["complete", "error", "interrupted"].includes(m.status))
    return {
      stage: -1,
      title: "Connecting to the meeting",
      hint: "The recording status will appear when Minute connects.",
    };
  if (m.status === "complete") {
    if (hasSummary)
      return {
        stage: 2,
        title: "Your meeting recap is ready",
        hint: m.can_manage
          ? "Read the recap, ask a question, or share it with a teammate."
          : "Read the recap below or ask about a decision.",
      };
    return hasText
      ? {
          stage: -1,
          title: m.recap_pending ? "Transcript ready · Recap pending" : "Your transcript is ready",
          hint: m.can_manage
            ? "Select Generate to create the summary. You can already ask questions about the transcript."
            : "You can read the transcript and ask questions about it.",
        }
      : {
          stage: -1,
          title: "Meeting ended without a transcript",
          hint: m.can_manage
            ? "If you have a recording, upload it under More options."
            : "No speech was saved for this meeting.",
        };
  }
  if (["processing", "indexing", "transcribing"].includes(m.status))
    return {
      stage: 1,
      title:
        m.status === "transcribing"
          ? "Transcribing audio"
          : "Preparing your recap",
      hint: "Minute is processing the audio on your computer. The recap will appear here.",
    };
  if (["error", "interrupted"].includes(m.status))
    return {
      stage: -1,
      title: "Processing stopped",
      hint: "Check the details below. You can upload a recording under More options.",
    };
  if (m.status === "recording")
    return {
      stage: 0,
      title: "Recording in progress",
      hint:
        bot?.state === "recording"
          ? "The assistant is recording the call. The transcript appears below as speech is processed."
          : "Minute is receiving audio from your shared tab. Speech will appear below.",
    };
  if (bot?.state === "waiting")
    return {
      stage: -1,
      title: "Waiting for the host to admit the assistant",
      hint: "In Google Meet, admit the assistant’s request. Recording starts after it joins.",
    };
  if (bot?.state === "opening")
    return {
      stage: -1,
      title: "Opening Google Meet",
      hint: "Minute is checking the entry screen. Watch here for the admission status.",
    };
  if (bot?.state === "entering")
    return {
      stage: -1,
      title: "The assistant is connecting",
      hint: "Meet is processing the join. Recording starts when the assistant is in the call.",
    };
  if (
    bot?.state === "restricted" &&
    ["same_account", "identity_mismatch", "sign_in"].includes(bot.reason)
  )
    return {
      stage: -1,
      title:
        bot.reason === "same_account"
          ? "This Google account is already in the call"
          : "Verify the assistant’s Google account",
      hint: "Enter a separate assistant email below, sign in once in the setup window, then invite it to this meeting.",
      accountSetup: true,
    };
  if (bot?.reason === "profile_busy")
    return {
      stage: -1,
      title: "The assistant’s browser is already open",
      hint: "Finish sign-in and close the setup window. If the assistant is in another meeting, retry after it leaves.",
      retryGuest: true,
    };
  if (bot?.state === "restricted" && bot.reason === "entry_denied")
    return {
      stage: -1,
      title: "Google Meet blocked the assistant",
      hint: "No request reached the host. Choose an assistant account with permission to join this meeting.",
      accountSetup: true,
    };
  if (
    bot?.state === "error" &&
    /target page, context or browser has been closed|assistant browser closed/i.test(
      bot.message,
    )
  )
    return {
      stage: -1,
      title: "The assistant’s browser closed",
      hint: "Invite the assistant again. Keep its window open and watch your Meet tab for an admission request.",
      retryGuest: true,
    };
  if (
    ["restricted", "error"].includes(bot?.state) ||
    (bot?.state === "joined" && bot.message?.includes("unavailable"))
  )
    return {
      stage: -1,
      title: "The assistant could not start recording",
      hint: "Check the details below. You can also record audio from your Meet tab.",
    };
  if (bot?.state === "joined")
    return {
      stage: -1,
      title: "The assistant has joined",
      hint: "Minute will confirm here when recording starts.",
    };
  return {
    stage: -1,
    title: "Recording has not started",
    hint: m.meeting_url
      ? "Invite the assistant under More options, or choose Record Meet tab."
      : "Upload your meeting audio under More options.",
  };
}
