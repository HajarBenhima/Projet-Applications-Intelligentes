import { Check, Copy } from "lucide-react";
import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

// Les renvois « [1] » de l'assistant documentaire deviennent des liens internes #cite-1.
// L'espace avant le renvoi est retiré pour qu'il colle au mot, comme un appel de note.
const withCitations = (text) => text.replace(/[ \u00a0]*\[(\d{1,2})\](?!\()/g, "[$1](#cite-$1)");

function CodeBlock({ children }) {
  const [copied, setCopied] = useState(false);
  const code = String(children?.props?.children ?? "").replace(/\n$/, "");
  const language = /language-(\w+)/.exec(children?.props?.className ?? "")?.[1];
  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };
  return (
    <div className="md-code">
      <div className="md-code-bar">
        <span>{language ?? "texte"}</span>
        <button type="button" className="md-code-copy" onClick={copy}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />} {copied ? "Copié" : "Copier"}
        </button>
      </div>
      <pre><code>{code}</code></pre>
    </div>
  );
}

// Réponse en Markdown (titres, listes, tableaux, citations, code). `sources` sert aux renvois [n].
export default function Markdown({ text, sources = [], onCite }) {
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          pre: CodeBlock,
          table: ({ children }) => <div className="md-table"><table>{children}</table></div>,
          a: ({ href = "", children }) => {
            const cite = /^#cite-(\d+)$/.exec(href);
            if (cite) {
              const n = Number(cite[1]);
              const source = sources[n - 1];
              if (!source) return <span className="cite cite-missing">{n}</span>;
              return (
                <button type="button" className="cite" onClick={() => onCite?.(n)}
                  data-tip={`${source.document}, page ${source.page}`} aria-label={`Source ${n} : ${source.document}, page ${source.page}`}>
                  {n}
                </button>
              );
            }
            return <a href={href} target="_blank" rel="noreferrer">{children}</a>;
          },
        }}
      >
        {sources.length ? withCitations(text) : text}
      </ReactMarkdown>
    </div>
  );
}
