(function (global) {
  function parseSuffix(value) {
    if (typeof value !== "string") return null;
    const trimmed = value.trim();
    const match = trimmed.match(/^(.*?)(\d+)$/);
    if (!match || !match[1]) return null;
    return {
      prefix: match[1],
      number: Number(match[2]),
      padding: match[2].length,
    };
  }

  function nextFilledValue(value, offset, mode) {
    if (mode === "copy") {
      return value;
    }
    const parsed = parseSuffix(String(value ?? ""));
    if (!parsed) {
      return value;
    }
    return `${parsed.prefix}${String(parsed.number + offset).padStart(parsed.padding, "0")}`;
  }

  function generateFillRange(sourceValue, count, mode) {
    return Array.from({ length: Math.max(0, count) }, (_, index) =>
      nextFilledValue(sourceValue, index + 1, mode)
    );
  }

  const api = {
    parseSuffix,
    nextFilledValue,
    generateFillRange,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  global.FillDownUtils = api;
})(typeof window !== "undefined" ? window : globalThis);
