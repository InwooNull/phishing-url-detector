// 테스트용: URL 목록(JSON 배열 파일)을 받아 JS 쪽 특징값·규칙 점수·모델 확률을 JSON 으로 출력한다.
// ml/tests/test_parity.py 가 이 결과를 Python 결과와 비교한다.
//   node extension/tests/dump.mjs urls.json [--model]
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createFeatureExtractor } from "../features.js";
import { scoreRules } from "../rules.js";
import { createModel } from "../model.js";

const EXT = join(dirname(fileURLToPath(import.meta.url)), "..");
const readJson = (p) => JSON.parse(readFileSync(p, "utf-8"));

const lists = readJson(join(EXT, "data", "lists.json"));
const rules = readJson(join(EXT, "data", "rules.json"));
const fx = createFeatureExtractor(lists);
const urls = readJson(process.argv[2]);
const model = process.argv.includes("--model") ? createModel(readJson(join(EXT, "model", "model.json"))) : null;

const out = urls.map((u) => {
  const features = fx.extractFeatures(u);
  if (!features) return null;
  const row = { features, rule_score: scoreRules(rules, features).score };
  if (model) row.prob = model.predict(features).prob;
  return row;
});
process.stdout.write(JSON.stringify(out));
