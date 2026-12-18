"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { getGraph, type LearnerNodeView } from "@/lib/api";
import { QuestPlayer } from "@/components/QuestPlayer";

export default function QuestPage() {
  const params = useParams<{ id: string; nodeId: string }>();
  const [learner, setLearner] = useState<LearnerNodeView | null>(null);
  const [title, setTitle] = useState("Quest");

  useEffect(() => {
    void (async () => {
      try {
        const graph = await getGraph(params.id);
        const node = graph.nodes.find((n) => n.id === params.nodeId);
        if (node) {
          setTitle(node.title_en);
          setLearner(node.learner);
        }
      } catch {
        /* player still works without the HUD metadata */
      }
    })();
  }, [params.id, params.nodeId]);

  return (
    <QuestPlayer
      campaignId={params.id}
      nodeId={params.nodeId}
      nodeTitle={title}
      learner={learner}
    />
  );
}
