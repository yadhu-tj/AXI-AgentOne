import assert from "node:assert/strict";
import { test } from "node:test";
import { encodeWav, SAMPLE_RATE, voiceTurns } from "./voice.mjs";

test("exports mono 16-bit PCM at 16 kHz and reduces higher sample rates", async () => {
  const audio = encodeWav(new Float32Array(48000).fill(0.5), 48000);
  const bytes = Buffer.from(await audio.arrayBuffer());
  assert.equal(audio.type, "audio/wav");
  assert.equal(bytes.toString("ascii", 0, 4), "RIFF");
  assert.equal(bytes.toString("ascii", 8, 12), "WAVE");
  assert.equal(bytes.readUInt16LE(20), 1);
  assert.equal(bytes.readUInt16LE(22), 1);
  assert.equal(bytes.readUInt32LE(24), SAMPLE_RATE);
  assert.equal(bytes.readUInt16LE(34), 16);
  assert.equal(bytes.readUInt32LE(40), 32000);
  assert.equal(bytes.readInt16LE(44), 16384);
});

test("silence alone stays local and short speech yields multiple independent turns", () => {
  const turns = [];
  const { feed, flush } = voiceTurns((audio) => turns.push(audio));
  const quiet = new Float32Array(1600);
  const speaking = new Float32Array(1600).fill(0.03);
  for (let index = 0; index < 120; index++) feed(quiet, SAMPLE_RATE);
  assert.equal(turns.length, 0);
  assert.equal(flush(), false);
  for (let turn = 0; turn < 2; turn++) {
    for (let index = 0; index < 3; index++) feed(speaking, SAMPLE_RATE);
    for (let index = 0; index < 8; index++) feed(quiet, SAMPLE_RATE);
  }
  assert.equal(turns.length, 2);
  assert.ok(turns.every((audio) => audio.size > 16000 && audio.size < 48000));
  for (let index = 0; index < 4; index++) feed(new Float32Array(1600).fill(0.001), SAMPLE_RATE);
  assert.equal(turns.length, 2);
  assert.equal(flush(), true);
  assert.equal(turns.length, 3);
});
