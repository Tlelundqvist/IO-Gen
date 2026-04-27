const assert = require("node:assert/strict");
const path = require("node:path");

const fillDown = require(path.resolve(__dirname, "../../backend/static/utils/fill_down.js"));

assert.deepEqual(fillDown.parseSuffix("DI_01"), {
  prefix: "DI_",
  number: 1,
  padding: 2,
});
assert.deepEqual(fillDown.parseSuffix("PUMP_A_099"), {
  prefix: "PUMP_A_",
  number: 99,
  padding: 3,
});
assert.equal(fillDown.parseSuffix("123"), null);
assert.equal(fillDown.parseSuffix("Signal"), null);

assert.equal(fillDown.nextFilledValue("DI_01", 1, "increment"), "DI_02");
assert.equal(fillDown.nextFilledValue("PUMP_A_099", 2, "increment"), "PUMP_A_101");
assert.equal(fillDown.nextFilledValue("BOOL", 1, "increment"), "BOOL");
assert.equal(fillDown.nextFilledValue("AI_Level", 4, "copy"), "AI_Level");

assert.deepEqual(fillDown.generateFillRange("DI_01", 3, "increment"), [
  "DI_02",
  "DI_03",
  "DI_04",
]);
assert.deepEqual(fillDown.generateFillRange("Alarm", 2, "copy"), [
  "Alarm",
  "Alarm",
]);

console.log("fill_down.js tests passed");
