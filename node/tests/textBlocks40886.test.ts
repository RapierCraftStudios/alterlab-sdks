/** #40886: ObservationSnapshot types text_blocks and text_truncated (API #40885). */
import { ActionObservation } from "../src/index";

describe("observation snapshot text fields (#40886)", () => {
  it("types text_blocks and text_truncated", () => {
    const observation: ActionObservation = {
      verified: true,
      readiness: "stable",
      snapshot: {
        title: "t",
        text_blocks: ["Price: $5", "In stock"],
        text_truncated: false,
      },
    };
    const blocks: string[] | undefined = observation.snapshot?.text_blocks;
    expect(blocks).toEqual(["Price: $5", "In stock"]);
    expect(observation.snapshot?.text_truncated).toBe(false);
  });
});
