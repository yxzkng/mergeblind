"use strict";
const $ = id => document.getElementById(id);
const words = {
  en: {
    title: "Can these PRs merge safely?",
    intro: "Two agents changed different files. See what happens when their branches meet.",
    note: "Replay of real Git merges and MergeBlind scans. No code leaves your browser.",
    install: "Install the GitHub Action", source: "View demo source", language: "한국어",
    run: ["Simulate merge", "Apply fix & recheck", "Try next scenario"],
    reset: "Reset", pass: "✓ Clear", clean: "✓ Git merged cleanly",
    risk: "⚠ MergeBlind found a risk", clear: "✓ MergeBlind clear",
    cases: [
      ["API route", "Move orders to v2", "Fetch orders", "The client still requests /v1/orders. The server now only handles /v2/orders.", "The client now calls /v2/orders. The route matches."],
      ["Function call", "Add exchange rate", "Price a cart", "The cart passes one argument. The updated total function requires two.", "The cart now passes the amount and the exchange rate."],
      ["DB migration", "Create orders", "Create ledger", "Both migrations claim version 42. Flyway needs a unique version for each migration.", "The unpublished ledger migration now uses version 43."],
      ["Environment", "Rename mail host", "Send receipts", "The new mailer reads MAIL_HOST, which disappeared from the example configuration.", "The mailer now reads SMTP_HOST. Check the deployed value too."]
    ]
  },
  ko: {
    title: "이 두 PR, 합쳐도 괜찮을까?",
    intro: "두 에이전트가 서로 다른 파일을 수정했어요. 두 브랜치를 합치면 어떻게 될까요?",
    note: "실제 Git 병합과 MergeBlind 검사 결과를 재생해요. 코드는 외부로 전송되지 않아요.",
    install: "GitHub Action 설치하기", source: "데모 소스 보기", language: "English",
    run: ["병합 시뮬레이션", "수정하고 다시 검사", "다음 사례 보기"],
    reset: "초기화", pass: "✓ 통과", clean: "✓ Git 충돌 없음",
    risk: "⚠ MergeBlind 위험 발견", clear: "✓ MergeBlind 통과",
    cases: [
      ["API 경로", "주문 API를 v2로 이전", "주문 목록 조회", "클라이언트는 /v1/orders를 호출하지만 서버에는 /v2/orders만 남았어요.", "클라이언트도 /v2/orders를 호출하도록 경로를 맞췄어요."],
      ["함수 호출", "환율 인자 추가", "장바구니 가격 계산", "장바구니가 인자를 하나만 넘겨요. 변경된 total 함수는 두 개가 필요해요.", "장바구니에서 금액과 환율을 함께 넘기도록 수정했어요."],
      ["DB 마이그레이션", "주문 테이블 생성", "원장 테이블 생성", "두 마이그레이션이 모두 버전 42를 사용해요. Flyway에서는 버전이 각각 달라야 해요.", "아직 배포하지 않은 원장 마이그레이션을 버전 43으로 바꿨어요."],
      ["환경변수", "메일 호스트 이름 변경", "영수증 발송", "새 메일 코드가 설정 예시에서 사라진 MAIL_HOST를 참조해요.", "메일 코드가 SMTP_HOST를 읽도록 수정했어요. 실제 배포 환경의 값도 확인하세요."]
    ]
  }
};
let lang = location.search.includes("lang=ko") ? "ko" : "en";
let active = Math.max(0, scenarios.findIndex(s => s.id === location.hash.slice(1)));
let phase = 0;

function robot(right) {
  // Small, distinct pixel silhouettes for the two agents.
  const antenna = right ? 'M9 3h4v5H9zM27 3h4v5h-4zM12 8h16v3H12z' :
    'M18 1h5v5h-5zM19 5h3v7h-3z';
  const eyes = right ? 'M10 19h4v-2h3v5h-7zm13-2h3v2h4v3h-7z' : 'M12 17h4v6h-4zm12 0h4v6h-4z';
  return '<svg class="robot" aria-hidden="true" viewBox="0 0 40 40" fill="currentColor">' +
    '<path d="' + antenna + 'M7 10h26v4h4v14h-4v4H7v-4H3V14h4zM0 18h3v7H0zm37 0h3v7h-3zM10 33h7v4h-7zm13 0h7v4h-7z"/>' +
    '<path fill="#172342" d="M9 14h22v2h2v9h-2v2H9v-2H7v-9h2z"/><path fill="white" d="' + eyes + '"/></svg>';
}
function node(tag, text, style) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (style) el.className = style;
  return el;
}
function codeLine(line, n, highlight) {
  const row = node("span", "", "line " + highlight);
  row.dataset.line = n;
  const parts = line.split(/("[^"]*"|\b(?:return|def|export|function|const|import|from|CREATE|TABLE|PRIMARY|KEY|number)\b|\b\w+(?=\())/g);
  parts.forEach((part,i) => {
    if (i % 2 === 0) row.append(part);
    else row.append(node("span", part, part.startsWith('"') ? "str" : parts[i+1].startsWith("(") ? "fn" : "keyword"));
  });
  return row;
}
function card(right, data, t, labels) {
  const side = right ? "right" : "left";
  const [file, body] = Object.entries(right && phase === 2 ? data.fixed : data[side])[0];
  const article = node("article", "");
  const top = node("div", "", "identity");
  top.innerHTML = robot(right);
  const heading = node("div", "");
  heading.append(node("div", right ? "Agent B · #15" : "Agent A · #12", "branch"),
                 node("h2", labels[right ? 2 : 1]));
  top.append(heading);
  if (data.results["main_" + side].status === "clear") top.append(node("span", t.pass, "pass"));
  const name = node("div", "", "file");
  name.innerHTML = '<svg width="14" height="16" viewBox="0 0 14 16" fill="none" stroke="currentColor" aria-hidden="true"><path d="M2 1h6l4 4v10H2zM8 1v5h4M4 9h6m-6 3h4"/></svg>';
  name.append(file);
  const pre = node("pre", "");
  const evidence = data.results.left_right.issues[0].evidence;
  const marked = phase === 1 ? "focus" : phase === 2 ? "fixed" : "";
  if (data.id === "migration" && marked) name.classList.add(marked);
  body.split("\n").forEach((line,i) => {
    const relevant = evidence.some(e => e.ref === side && e.path === file && e.line === i + 1);
    const arg = !right && data.id === "function" && i === 1;
    pre.append(codeLine(line, i+1, data.id !== "migration" && (relevant || arg) ? marked : ""));
  });
  article.append(top,name,pre);
  return article;
}
function render() {
  const t = words[lang], data = scenarios[active], labels = t.cases[active];
  document.documentElement.lang = lang;
  for (const id of ["title","intro","note","install","source","language","reset"]) $(id).textContent = t[id];
  $("cases").setAttribute("aria-label",lang === "ko" ? "검사 사례" : "Scenarios");
  t.cases.forEach((entry,i) => {
    const button = $("cases").children[i];
    button.textContent = entry[0];
    button.setAttribute("aria-pressed", String(i === active));
  });
  $("pair").replaceChildren(card(false,data,t,labels),card(true,data,t,labels));
  $("outcome").replaceChildren();
  if (phase) {
    const pair = phase === 2 ? data.results.left_fixed : data.results.left_right;
    const issue = pair.issues[0];
    const verdict = node("div", "", "verdict");
    if (!pair.conflicts.length) verdict.append(node("span", t.clean));
    verdict.append(node("span", t[pair.status], pair.status));
    $("outcome").append(verdict,node("p",labels[phase+2]));
    if (issue) $("outcome").append(node("code",issue.rule + " · " + issue.key));
  }
  $("runText").textContent = t.run[phase];
  $("reset").hidden = !phase;
}
function select(i) {
  active = i;
  phase = 0;
  render();
}
scenarios.forEach((s,i) => {
  const button = node("button", "");
  button.onclick = () => select(i);
  $("cases").append(button);
});
$("language").onclick = () => { lang = lang === "ko" ? "en" : "ko"; render(); };
$("reset").onclick = () => { select(active); $("run").focus({preventScroll:true}); };
$("run").onclick = () => {
  if (phase === 2) {
    select((active+1) % scenarios.length);
    $("cases").scrollIntoView({block:"nearest"});
  } else {
    phase++;
    render();
    $("run").scrollIntoView({block:"nearest"});
  }
};
render();
