const form = document.querySelector("#mist-cost-form");
const result = document.querySelector("#mist-cost-result");
const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

form.addEventListener("submit", event => event.preventDefault());
form.addEventListener("input", () => {
  const names = ["hours", "watts", "liters", "water", "power"];
  const inputs = names.map(name => form.elements.namedItem(name));
  const numbers = inputs.map(input => input.valueAsNumber);

  if (!form.checkValidity() || !numbers.every(Number.isFinite)) {
    result.value = "Enter a valid number in each field.";
    return;
  }

  const [hours, watts, litersPerHour, waterPrice, powerPrice] = numbers;
  const litersUsed = hours * litersPerHour;
  const kwh = hours * watts / 1000;
  const total = litersUsed / 3.785411784 * waterPrice + kwh * powerPrice;
  result.value = `${dollars.format(total)} total · ${litersUsed.toFixed(1)} L water · ${kwh.toFixed(2)} kWh`;
});
