import { listItemsStrict, type KnowledgeItem } from "@/lib/knowledge";

const PAGE = 100;

/** Every video of the library, newest first. The server cuts the pages by position, and a video that is added or
 *  deleted meanwhile moves all positions behind it. So each page starts with the last video of the page before: when
 *  another one stands there, the list has moved and is read again from the start. `wanted` ends an outdated load. */
export async function listAllVideos(wanted: () => boolean): Promise<KnowledgeItem[]> {
  for (let attempt = 0; ; attempt++) {
    const all = new Map<string, KnowledgeItem>();
    let last: string | null = null;
    let moved = false;
    for (let offset = 0; wanted(); offset += PAGE - 1) {
      const result = await listItemsStrict({ source_type: "youtube", limit: PAGE, offset });
      const page = Array.isArray(result.items) ? result.items : [];
      moved ||= last !== null && page[0]?.id !== last;
      if (moved && attempt < 3) break;   // a list that never rests is shown as it was read
      for (const item of page) all.set(item.id, item);
      if (page.length < PAGE) break;     // `count` is the length of this page, not of the whole list
      last = page[page.length - 1]!.id;
    }
    if (!moved || attempt >= 3 || !wanted()) return [...all.values()];
  }
}
