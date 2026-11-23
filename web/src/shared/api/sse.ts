export async function* readSse(body: ReadableStream<Uint8Array>) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let event = "";
  let data: string[] = [];

  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });

      let ending = /\r\n|[\r\n]/.exec(buffer);
      while (ending && !(ending[0] === "\r" && ending.index === buffer.length - 1 && !done)) {
        const line = buffer.slice(0, ending.index);
        buffer = buffer.slice(ending.index + ending[0].length);
        if (!line) {
          if (data.length) yield { event, data: data.join("\n") };
          event = "";
          data = [];
        } else {
          const colon = line.indexOf(":");
          const field = colon === -1 ? line : line.slice(0, colon);
          const value = colon === -1 ? "" : line.slice(colon + 1).replace(/^ /, "");
          if (field === "event") event = value;
          if (field === "data") data.push(value);
        }
        ending = /\r\n|[\r\n]/.exec(buffer);
      }
      if (done) break;
    }
  } finally {
    try {
      await reader.cancel();
    } catch {
      // The body can already be closed after an aborted request.
    } finally {
      reader.releaseLock();
    }
  }
}
