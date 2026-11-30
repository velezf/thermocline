import { test } from "node:test";
import assert from "node:assert/strict";
import { parseInput, inputValue } from "../../../src/thermocline/static/js/logbook/edit.js";

test("numbers in display units go back to SI", () => {
  assert.ok(Math.abs(parseInput("depth", "100", "imperial").value - 30.48) < 1e-9);
  assert.equal(parseInput("depth", "30", "metric").value, 30);
  assert.ok(Math.abs(parseInput("pressure", "3000", "imperial").value - 206.84) < 0.01);
  assert.ok(Math.abs(parseInput("weight", "10", "imperial").value - 4.5359) < 0.001);
  assert.equal(parseInput("weight", " 6,5 ", "metric").value, 6.5); // comma decimal
});

test("empty numbers clear the field; junk is an error", () => {
  assert.equal(parseInput("depth", "  ", "metric").value, null);
  assert.ok(parseInput("depth", "deep", "metric").error);
  assert.ok(parseInput("depth", "-3", "metric").error);
});

test("text, tags and rating", () => {
  assert.equal(parseInput("text", "  Sam  ", "metric").value, "Sam");
  assert.equal(parseInput("tags", "wreck ,night,, wreck", "metric").value, "wreck, night");
  assert.equal(parseInput("rating", "4", "metric").value, 4);
  assert.equal(parseInput("rating", "", "metric").value, null);
  assert.ok(parseInput("rating", "6", "metric").error);
  assert.ok(parseInput("rating", "2.5", "metric").error);
});

test("inputValue shows SI values in display units for editing", () => {
  assert.equal(inputValue("depth", 30.48, "imperial"), "100");
  assert.equal(inputValue("depth", 12.34, "metric"), "12.3");
  assert.equal(inputValue("pressure", 200, "metric"), "200");
  assert.equal(inputValue("pressure", 206.843, "imperial"), "3000");
  assert.equal(inputValue("depth", null, "metric"), "");
  assert.equal(inputValue("text", "Sam", "metric"), "Sam");
  assert.equal(inputValue("rating", 3, "metric"), "3");
});

test("display formats a stored SI value for its kind", async () => {
  const { display } = await import("../../../src/thermocline/static/js/logbook/edit.js");
  assert.equal(display("depth", "21.4", "imperial"), "70 ft"); // whole feet
  assert.equal(display("depth", "21.4", "metric", 1), "21.4 m");
  assert.equal(display("depth", 21.4, "metric"), "21.4 m");
  assert.equal(display("temp", "26.5", "metric"), "27 °C");
  assert.equal(display("temp", "27.1", "imperial", 1), "80.8 °F");
  assert.equal(display("pressure", "200", "imperial"), "2901 psi");
  assert.equal(display("weight", "4", "metric"), "4 kg");
  assert.equal(display("knots", "0.5", "metric"), "1.0 kn");
  assert.equal(display("depth", "", "metric"), "—");
  assert.equal(display("depth", null, "metric"), "—");
});
