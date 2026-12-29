import { describe, expect, it } from "vitest";
import { EMPTY_CALCULATOR, formatNumber, pressKey } from "./calculator";

const press = (keys: string, from = EMPTY_CALCULATOR) => [...keys].reduce(pressKey, from);
const result = (keys: string) => formatNumber(press(keys).entry);

describe("calculator", () => {
  it.each([
    ["2+3×4=", "20"],
    ["0,1+0,2=", "0,3"],
    ["7−9=", "−2"],
    ["10÷4=", "2,5"],
    ["200+10%=", "220"],
    ["50%", "0,5"],
    ["5+−3=", "2"],
    ["5+5+", "10"],
    ["5+100%+", "10"],
    ["12⌫", "1"],
    ["9⌫⌫", "0"],
    ["1,,5", "1,5"],
    ["007", "7"],
    ["2+3=4", "4"],
  ])("%s gives %s", (keys, expected) => expect(result(keys)).toBe(expected));

  it("reports division by zero and recovers with the next digit", () => {
    const failed = press("8÷0=");
    expect(failed.error).toMatch(/zero/);
    expect(press("7", failed)).toMatchObject({ entry: "7", error: null });
  });

  it("keeps the last three results, also after C", () => {
    expect(press("1+1=2+2=3+3=4+4=C").history).toEqual(["4 + 4 = 8", "3 + 3 = 6", "2 + 2 = 4"]);
  });
});
