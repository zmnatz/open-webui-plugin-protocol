export async function report(form) {
  await fetch("/sightings", { method: "POST", body: new FormData(form) });
}
