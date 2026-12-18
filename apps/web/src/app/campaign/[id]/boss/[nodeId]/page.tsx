"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { getGraph } from "@/lib/api";
import { FeynmanBossArena } from "@/components/FeynmanBossArena";

export default function BossPage() {
  const params = useParams<{ id: string; nodeId: string }>();
  const [title, setTitle] = useState("Feynman Boss");

  useEffect(() => {
    void (async () => {
      try {
        const graph = await getGraph(params.id);
        const node = graph.nodes.find((n) => n.id === params.nodeId);
        if (node) setTitle(node.title_en);
      } catch {
        /* arena still works with the default title */
      }
    })();
  }, [params.id, params.nodeId]);

  return (
    <FeynmanBossArena
      campaignId={params.id}
      nodeId={params.nodeId}
      nodeTitle={title}
    />
  );
}
