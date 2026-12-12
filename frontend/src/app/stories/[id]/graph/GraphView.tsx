"use client";

import {
  Background, BackgroundVariant, Controls, Handle, Position, ReactFlow, ReactFlowProvider,
  useReactFlow, type Edge, type Node, type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useId, useMemo, useState } from "react";
import { PixelIcon } from "@/components/PixelIcon";
import { ErrorNote, RetroLoader, Tag, Window } from "@/components/ui";
import { forceLayout } from "@/lib/forceLayout";
import { useContradictions, useGraph, useStory } from "@/lib/hooks";
import { STORY_LABELS, labelInfo } from "@/lib/labels";
import { useStoryId } from "../StoryShell";

type EntityData = { name: string; label: string; connections: number; flagged: boolean; dim: boolean };

function EntityNode({ data, selected }: NodeProps<Node<EntityData>>) {
  const info = labelInfo(data.label);
  return (
    <div
      className={`px-frame flex items-center gap-2 bg-dusk px-3 py-2 transition-opacity ${data.dim ? "opacity-30" : ""}`}
      style={{
        ["--frame" as string]: selected ? "#f1ecfa" : data.flagged ? "#f5c96a" : info.color + "99",
        boxShadow: undefined,
      }}
      title={`${data.name} · ${info.name}${data.flagged ? " · in an open contradiction" : ""}`}
    >
      <Handle type="target" position={Position.Top} className="!h-1 !w-1 !border-0 !bg-transparent" />
      <span className="h-2.5 w-2.5 shrink-0" style={{ background: info.color }} />
      <span className="max-w-40 truncate text-[13px] font-medium text-ink">{data.name}</span>
      {data.flagged && <PixelIcon name="warn" size={11} className="text-gold" />}
      <Handle type="source" position={Position.Bottom} className="!h-1 !w-1 !border-0 !bg-transparent" />
    </div>
  );
}

const nodeTypes = { entity: EntityNode };

/** Refits the view when the set of shown nodes changes (the fitView prop covers the first render). */
function FitView({ signature }: { signature: string }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    // after React Flow has measured the new nodes
    const t = setTimeout(() => fitView({ padding: 0.2, duration: 300 }), 60);
    return () => clearTimeout(t);
  }, [signature, fitView]);
  return null;
}

export function GraphView() {
  const storyId = useStoryId();
  const sliderId = useId();
  const { data: story } = useStory(storyId);
  const [upTo, setUpTo] = useState<number | null>(null);
  const { data: graph, error, isLoading, mutate } = useGraph(storyId, upTo);
  const { data: contradictions } = useContradictions(storyId);
  const [selectedNode, setSelectedNode] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null);
  const [onlyFlagged, setOnlyFlagged] = useState(false);

  // entities named in open contradictions
  const flagged = useMemo(() => {
    const s = new Set<string>();
    for (const c of contradictions?.contradictions ?? []) {
      if (c.status !== "detected" && c.status !== "confirmed") continue;
      for (const name of (c.shared_entities ?? "").split(",")) if (name.trim()) s.add(name.trim().toLowerCase());
    }
    return s;
  }, [contradictions]);

  // characters, places, factions, artifacts... (dates and numbers would only be clutter)
  const graphNodes = useMemo(() => graph?.nodes.filter((n) => STORY_LABELS.has(n.label)) ?? [], [graph]);
  const positions = useMemo(
    () => graph ? forceLayout(graphNodes.map((n) => n.id), graph.edges) : {},
    [graph, graphNodes],
  );

  const neighbours = useMemo(() => {
    if (!graph || !selectedNode) return null;
    const s = new Set([selectedNode]);
    for (const e of graph.edges) {
      if (e.source === selectedNode) s.add(e.target);
      if (e.target === selectedNode) s.add(e.source);
    }
    return s;
  }, [graph, selectedNode]);

  const { nodes, edges } = useMemo(() => {
    if (!graph) return { nodes: [] as Node<EntityData>[], edges: [] as Edge[] };
    const isFlagged = (id: string) => flagged.has(id.toLowerCase());
    const keep = (id: string) => !onlyFlagged || isFlagged(id) ||
      graph.edges.some((e) => (e.source === id && isFlagged(e.target)) || (e.target === id && isFlagged(e.source)));
    const nodes: Node<EntityData>[] = graphNodes.filter((n) => keep(n.id)).map((n) => ({
      id: n.id,
      type: "entity",
      position: positions[n.id] ?? { x: 0, y: 0 },
      selected: n.id === selectedNode,
      data: {
        name: n.id, label: n.label, connections: n.connections,
        flagged: isFlagged(n.id), dim: !!neighbours && !neighbours.has(n.id),
      },
    }));
    const shown = new Set(nodes.map((n) => n.id));
    const edges: Edge[] = graph.edges
      .filter((e) => shown.has(e.source) && shown.has(e.target))
      .map((e, i) => {
        const id = `${e.source}->${e.target}#${i}`;
        const lit = id === selectedEdge || (!!selectedNode && (e.source === selectedNode || e.target === selectedNode));
        const dim = !!neighbours && !lit;
        return {
          id,
          source: e.source,
          target: e.target,
          label: lit ? e.relation.toLowerCase().replace(/_/g, " ") : undefined,
          style: {
            stroke: lit ? "#67e8f9" : "#4a3d78",
            strokeWidth: Math.min(4, 1 + e.weight * 0.6),
            opacity: dim ? 0.2 : 1,
          },
          labelStyle: { fill: "#f1ecfa", fontFamily: "var(--font-vt323)", fontSize: 16 },
          labelBgStyle: { fill: "#11111f" },
          labelBgPadding: [6, 2] as [number, number],
        };
      });
    return { nodes, edges };
  }, [graph, graphNodes, positions, flagged, onlyFlagged, selectedNode, selectedEdge, neighbours]);

  const edgeInfo = useMemo(() => {
    if (!graph || !selectedEdge) return null;
    const i = Number(selectedEdge.split("#").pop());
    return graph.edges[i] ?? null;
  }, [graph, selectedEdge]);
  const nodeInfo = graph?.nodes.find((n) => n.id === selectedNode) ?? null;
  const nodeEdges = graph && selectedNode ? graph.edges.filter((e) => e.source === selectedNode || e.target === selectedNode) : [];

  const legend = useMemo(() => [...new Set(graphNodes.map((n) => n.label))].sort(), [graphNodes]);
  const chapters = story?.chapters.length ?? 0;

  if (error) return <ErrorNote error={error} onRetry={() => mutate()} />;

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <Window title="Knowledge graph" icon="graph" bodyClassName="relative h-[34rem] lg:h-[40rem]"
              actions={graph && <span className="terminal text-lg text-fog">{nodes.length} entities · {edges.length} links</span>}>
        {(isLoading && !graph) && <RetroLoader label="Mapping the world" />}
        {graph && graphNodes.length === 0 && (
          <p className="p-6 text-mist">No entities yet. They appear once a chapter has been read.</p>
        )}
        {graph && graphNodes.length > 0 && (
          <ReactFlowProvider>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={nodeTypes}
            minZoom={0.2}
            fitView
            fitViewOptions={{ padding: 0.2 }}
            nodesConnectable={false}
            onNodeClick={(_, n) => { setSelectedNode(n.id === selectedNode ? null : n.id); setSelectedEdge(null); }}
            onEdgeClick={(_, e) => { setSelectedEdge(e.id); setSelectedNode(null); }}
            onPaneClick={() => { setSelectedNode(null); setSelectedEdge(null); }}
            proOptions={{ hideAttribution: true }}
            className="moirail-flow"
          >
            <Background variant={BackgroundVariant.Dots} gap={22} size={1.5} color="#30264d" />
            <Controls showInteractive={false} />
            <FitView signature={`${upTo}-${onlyFlagged}-${nodes.length}`} />
          </ReactFlow>
          </ReactFlowProvider>
        )}
      </Window>

      <div className="space-y-6">
        <Window title="Lens" icon="eye" accent="cyan">
          <label htmlFor={sliderId} className="pixel mb-2 block text-[8px] uppercase text-fog">Chapters shown</label>
          <input
            id={sliderId}
            type="range"
            min={1}
            max={Math.max(1, chapters)}
            value={upTo ?? chapters}
            disabled={chapters < 2}
            onChange={(e) => {
              const v = Number(e.target.value);
              setUpTo(v >= chapters ? null : v);
            }}
            className="w-full accent-[#a78bfa]"
          />
          <p className="terminal mb-4 text-xl text-ink">
            {upTo ? `chapters 1 – ${upTo}` : `all ${chapters} chapter${chapters === 1 ? "" : "s"}`}
          </p>
          <label className="flex cursor-pointer items-center gap-3 text-sm text-ink">
            <input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)}
                   className="h-4 w-4 accent-[#f5c96a]" />
            Only entities in open contradictions
            <span className="terminal text-lg text-gold">({flagged.size})</span>
          </label>
        </Window>

        <Window title="Details" icon="journal">
          {edgeInfo ? (
            <div className="space-y-3">
              <p className="text-ink">
                <strong>{edgeInfo.source}</strong>{" "}
                <span className="terminal text-xl text-cyan">{edgeInfo.relation.toLowerCase().replace(/_/g, " ")}</span>{" "}
                <strong>{edgeInfo.target}</strong>
              </p>
              {edgeInfo.sentence && <blockquote className="border-l-4 border-cyan bg-void/50 p-3 text-sm leading-relaxed text-ink">“{edgeInfo.sentence}”</blockquote>}
              {edgeInfo.weight > 1 && <p className="terminal text-lg text-fog">mentioned {edgeInfo.weight}×</p>}
            </div>
          ) : nodeInfo ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-lg font-semibold text-ink">{nodeInfo.id}</span>
                <Tag>{labelInfo(nodeInfo.label).name}</Tag>
                {flagged.has(nodeInfo.id.toLowerCase()) && <Tag tone="gold">open contradiction</Tag>}
              </div>
              <ul className="space-y-1.5 text-sm">
                {nodeEdges.slice(0, 12).map((e, i) => (
                  <li key={i} className="text-mist">
                    <span className="terminal text-lg text-cyan">{e.relation.toLowerCase().replace(/_/g, " ")}</span>{" "}
                    <span className="text-ink">{e.source === nodeInfo.id ? e.target : `← ${e.source}`}</span>
                  </li>
                ))}
                {nodeEdges.length === 0 && <li className="text-mist">No relationships found yet.</li>}
              </ul>
            </div>
          ) : (
            <p className="text-sm text-mist">Select an entity to see its links, or a link to read the sentence it came from.</p>
          )}
        </Window>

        {legend.length > 0 && (
          <Window title="Legend" icon="star" accent="gold">
            <ul className="grid grid-cols-2 gap-2 text-sm">
              {legend.map((l) => (
                <li key={l} className="flex items-center gap-2 text-ink">
                  <span className="h-2.5 w-2.5" style={{ background: labelInfo(l).color }} />
                  {labelInfo(l).name}
                </li>
              ))}
              <li className="col-span-2 flex items-center gap-2 text-ink">
                <PixelIcon name="warn" size={11} className="text-gold" /> in an open contradiction
              </li>
            </ul>
          </Window>
        )}
      </div>
    </div>
  );
}
