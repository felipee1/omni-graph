import { CMS_BASE } from "../config";

export interface PageBlock {
  kind: string;
  text: string;
}

export async function fetchOrdersPageCopy(locale: string): Promise<PageBlock[]> {
  const response = await fetch(`${CMS_BASE}/v1/pages/orders?locale=${locale}`);
  if (!response.ok) {
    return [];
  }
  return (await response.json()) as PageBlock[];
}
