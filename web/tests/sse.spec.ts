import { expect, test } from "@playwright/test";
import { readSse } from "../src/shared/api/sse";

test("decodes UTF-8 and CRLF split across network chunks", async () => {
  const text = ": heartbeat\r\nevent: result\r\ndata: Первая строка\r\ndata: Вторая строка\r\n\r\ndata: Игнорируем неполное событие";
  const bytes = new TextEncoder().encode(text);
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
  expect(await Array.fromAsync(readSse(stream))).toEqual([
    { event: "result", data: "Первая строка\nВторая строка" },
  ]);
});
