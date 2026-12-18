// Run the model's Apache-2.0 Uzbek text front end from the local model directory.
import { pathToFileURL } from 'node:url';
import { readFileSync } from 'node:fs';

const frontend = await import(pathToFileURL(process.argv[2]).href);
const request = JSON.parse(readFileSync(0, 'utf8'));

function encode(text) {
  const result = frontend.phonemize(text);
  if (result.ids.length <= 500) return result.ids.length ? [result] : [];
  const middle = Math.floor(text.length / 2);
  const space = text.lastIndexOf(' ', middle);
  const split = space > 0 ? space : middle;
  return [...encode(text.slice(0, split)), ...encode(text.slice(split).trim())];
}

const sentences = frontend.splitSentences(String(request.text || ''));
process.stdout.write(JSON.stringify(sentences.flatMap(encode)));
