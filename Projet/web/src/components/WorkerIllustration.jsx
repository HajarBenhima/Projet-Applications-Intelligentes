// Illustration de la page de connexion : un ouvrier avec casque et gilet haute visibilité,
// encadré comme le fait la détection (cadres verts autour du casque et du gilet).
// Dessin original en SVG : aucune image externe, aucun droit d'image.
export default function WorkerIllustration() {
  return (
    <svg className="worker" viewBox="0 0 400 470" aria-hidden="true">
      <defs>
        <linearGradient id="w-helmet" x1="0" y1="0" x2="0.4" y2="1">
          <stop offset="0" stopColor="#ffe07a" /><stop offset="0.55" stopColor="#ffc83d" /><stop offset="1" stopColor="#f0a91a" />
        </linearGradient>
        <linearGradient id="w-vest" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ff9a3d" /><stop offset="1" stopColor="#f26a12" />
        </linearGradient>
        <linearGradient id="w-shirt" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2f3d7a" /><stop offset="1" stopColor="#1c2550" />
        </linearGradient>
        <linearGradient id="w-skin" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f8cfb0" /><stop offset="1" stopColor="#eeb38f" />
        </linearGradient>
        <linearGradient id="w-band" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f7f9fd" /><stop offset="0.5" stopColor="#d9dfec" /><stop offset="1" stopColor="#f1f4fa" />
        </linearGradient>
        <linearGradient id="w-tablet" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2a3358" /><stop offset="1" stopColor="#141a33" />
        </linearGradient>
      </defs>

      <ellipse cx="200" cy="458" rx="150" ry="10" fill="#0b1430" opacity="0.07" />

      {/* Buste : t-shirt marine et gilet orange à bandes réfléchissantes */}
      <path d="M62 470 V372 Q62 304 132 288 L268 288 Q338 304 338 372 V470 Z" fill="url(#w-shirt)" />
      <path d="M122 294 L180 290 L190 470 L96 470 L94 360 Q96 314 122 294 Z" fill="url(#w-vest)" />
      <path d="M278 294 L220 290 L210 470 L304 470 L306 360 Q304 314 278 294 Z" fill="url(#w-vest)" />
      <rect x="131" y="292" width="13" height="96" rx="2" fill="url(#w-band)" />
      <rect x="256" y="292" width="13" height="96" rx="2" fill="url(#w-band)" />
      <path d="M95 384 L186 382 L187 398 L95 400 Z" fill="url(#w-band)" />
      <path d="M305 384 L214 382 L213 398 L305 400 Z" fill="url(#w-band)" />
      <path d="M96 420 L188 418 L189 434 L96 436 Z" fill="url(#w-band)" />
      <path d="M304 420 L212 418 L211 434 L304 436 Z" fill="url(#w-band)" />
      <path d="M180 290 L200 330 L220 290" fill="none" stroke="#1c2550" strokeWidth="6" strokeLinejoin="round" />

      {/* Cou, oreilles, visage */}
      <rect x="181" y="240" width="38" height="56" rx="16" fill="#e9a985" />
      <circle cx="147" cy="210" r="11" fill="#eeb38f" />
      <circle cx="253" cy="210" r="11" fill="#eeb38f" />
      <ellipse cx="200" cy="206" rx="53" ry="59" fill="url(#w-skin)" />
      <path d="M150 190 Q152 168 166 160 L160 196 Z" fill="#3b2a24" />
      <path d="M250 190 Q248 168 234 160 L240 196 Z" fill="#3b2a24" />
      <path d="M174 200 Q182 195 190 200" fill="none" stroke="#3b2a24" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M210 200 Q218 195 226 200" fill="none" stroke="#3b2a24" strokeWidth="3.5" strokeLinecap="round" />
      <ellipse cx="182" cy="214" rx="5" ry="6" fill="#1b2140" />
      <ellipse cx="218" cy="214" rx="5" ry="6" fill="#1b2140" />
      <circle cx="184" cy="212" r="1.6" fill="#fff" />
      <circle cx="220" cy="212" r="1.6" fill="#fff" />
      <circle cx="168" cy="232" r="8" fill="#ff8a6b" opacity="0.22" />
      <circle cx="232" cy="232" r="8" fill="#ff8a6b" opacity="0.22" />
      <path d="M188 236 Q200 247 212 236" fill="none" stroke="#b5624b" strokeWidth="3.5" strokeLinecap="round" />

      {/* Casque */}
      <path d="M138 186 Q138 122 200 118 Q262 122 262 186 Z" fill="url(#w-helmet)" />
      <rect x="191" y="118" width="18" height="68" rx="9" fill="#f0a91a" opacity="0.55" />
      <path d="M154 168 Q160 138 186 128" fill="none" stroke="#fff" strokeWidth="6" strokeLinecap="round" opacity="0.55" />
      <path d="M124 188 Q200 172 276 188 L276 197 Q200 183 124 197 Z" fill="#e89a10" />

      {/* Tablette tenue devant le gilet */}
      <g transform="rotate(-7 268 420)">
        <rect x="200" y="372" width="148" height="100" rx="14" fill="url(#w-tablet)" />
        <rect x="209" y="381" width="130" height="82" rx="8" fill="#ffffff" />
        <circle cx="236" cy="412" r="15" fill="none" stroke="#eceef6" strokeWidth="6" />
        <path d="M236 397 A15 15 0 1 1 222 417" fill="none" stroke="#12b886" strokeWidth="6" strokeLinecap="round" />
        <rect x="262" y="400" width="62" height="7" rx="3.5" fill="#eceef6" />
        <rect x="262" y="400" width="48" height="7" rx="3.5" fill="#ff7a1a" />
        <rect x="262" y="414" width="62" height="7" rx="3.5" fill="#eceef6" />
        <rect x="262" y="414" width="30" height="7" rx="3.5" fill="#7c5cff" />
        <rect x="222" y="440" width="102" height="9" rx="4.5" fill="#f1f2f7" />
      </g>
      <ellipse cx="206" cy="436" rx="15" ry="13" fill="#eeb38f" />
      <ellipse cx="340" cy="414" rx="14" ry="12" fill="#eeb38f" />

      {/* Cadres de détection (coins) */}
      <g fill="none" stroke="#12b886" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round">
        <path d="M118 128 V108 H138" /><path d="M262 108 H282 V128" />
        <path d="M118 184 V204 H138" /><path d="M262 204 H282 V184" />
      </g>
      <g fill="none" stroke="#12b886" strokeWidth="4.5" strokeLinecap="round" strokeLinejoin="round" opacity="0.9">
        <path d="M84 318 V298 H104" /><path d="M296 298 H316 V318" />
        <path d="M84 446 V462 H104" />
      </g>

      {/* Petits éclats */}
      <path d="M332 92 l5 13 13 5 -13 5 -5 13 -5 -13 -13 -5 13 -5 z" fill="#ff9a3d" />
      <path d="M356 300 l3.5 9 9 3.5 -9 3.5 -3.5 9 -3.5 -9 -9 -3.5 9 -3.5 z" fill="#ffc83d" />
      <circle cx="350" cy="250" r="5" fill="#7c5cff" opacity="0.5" />
      <circle cx="58" cy="140" r="4" fill="#12b886" opacity="0.5" />
    </svg>
  );
}
