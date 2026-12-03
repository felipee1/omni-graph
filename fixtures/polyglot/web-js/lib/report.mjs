import { formatTotal } from "../src/api.js";

export class Report {
  render(total) {
    return formatTotal(total);
  }
}
