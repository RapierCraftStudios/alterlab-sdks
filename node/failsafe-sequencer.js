/* Jest test sequencer: runs the checked-in failsafe files first (cheapest first), then the rest in
 * jest's default order. List: ci/failsafe-order/sdk-node.txt (repo-relative paths, `#` comments). */
const fs = require("fs");
const path = require("path");
const Sequencer = require("@jest/test-sequencer").default;

const ORDER_FILE = path.resolve(__dirname, "../../ci/failsafe-order/sdk-node.txt");

function loadFailsafeOrder(file = ORDER_FILE) {
  if (!fs.existsSync(file)) return [];
  return fs
    .readFileSync(file, "utf8")
    .split("\n")
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith("#"));
}

/** Stable partition: failsafes in list order first, everything else keeps its incoming order. */
function orderByFailsafeList(items, order, pathOf) {
  const norm = (p) => p.split(path.sep).join("/");
  const rankOf = (item) => {
    const p = norm(pathOf(item));
    const i = order.findIndex((listed) => p === listed || p.endsWith("/" + listed));
    return i === -1 ? Infinity : i;
  };
  return items
    .map((item, idx) => ({ item, idx, r: rankOf(item) }))
    .sort((a, b) => (a.r === b.r ? a.idx - b.idx : a.r - b.r))
    .map((x) => x.item);
}

class FailsafeSequencer extends Sequencer {
  async sort(tests) {
    const sorted = await super.sort(tests);
    return orderByFailsafeList(sorted, loadFailsafeOrder(), (t) => t.path);
  }
}

module.exports = FailsafeSequencer;
module.exports.orderByFailsafeList = orderByFailsafeList;
module.exports.loadFailsafeOrder = loadFailsafeOrder;
module.exports.ORDER_FILE = ORDER_FILE;
