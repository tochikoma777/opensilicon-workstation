import { useEffect, useState } from "react";
import { fetchArtifacts } from "./api";
import type { Artifact } from "./types";

interface ArtifactsViewProps {
  runId: string;
  refreshToken: number;
}

function shortDigest(value: string | null): string {
  if (!value) return "—";
  return value.length > 20 ? `${value.slice(0, 12)}…${value.slice(-6)}` : value;
}

export default function ArtifactsView({
  runId,
  refreshToken,
}: ArtifactsViewProps) {
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setLoading(true);
    fetchArtifacts(runId)
      .then((data) => {
        if (!active) return;
        setArtifacts(data.artifacts);
        setError(null);
      })
      .catch((caught) => {
        if (!active) return;
        setError(caught instanceof Error ? caught.message : String(caught));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [runId, refreshToken]);

  if (loading) return <p className="panel-message">Loading artifacts…</p>;
  if (error) return <p className="panel-error">{error}</p>;

  return (
    <section className="artifacts-panel">
      {artifacts.length === 0 ? (
        <p className="panel-message">No artifacts published.</p>
      ) : (
        <table className="artifacts-table">
          <thead>
            <tr>
              <th>kind</th>
              <th>uri</th>
              <th>sha256</th>
              <th>geometry_digest</th>
              <th>size</th>
              <th>producer</th>
              <th>node</th>
              <th>seq</th>
            </tr>
          </thead>
          <tbody>
            {artifacts.map((artifact) => (
              <tr key={`${artifact.uri}-${artifact.sha256}`}>
                <td>{artifact.kind}</td>
                <td className="artifact-uri">{artifact.uri}</td>
                <td>
                  <code title={artifact.sha256}>
                    {shortDigest(artifact.sha256)}
                  </code>
                </td>
                <td data-testid="geometry-digest">
                  <code title={artifact.geometry_digest ?? undefined}>
                    {artifact.geometry_digest
                      ? shortDigest(artifact.geometry_digest)
                      : "—（未获得）"}
                  </code>
                </td>
                <td>{artifact.size ?? "—"}</td>
                <td>{artifact.producer ?? "—"}</td>
                <td>{artifact.node_id ?? "—"}</td>
                <td>{artifact.run_seq}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
