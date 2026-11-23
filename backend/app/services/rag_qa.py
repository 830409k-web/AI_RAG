from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import settings
from app.integrations.gemini.chat import GeminiChatClient
from app.services.rag_retrieve import retrieve_for_question
from app.services.rag_search import SearchHit

_SYSTEM = """당신은 '회사문서 AI' 한국어 도우미입니다. 직원과 자연스럽게 대화합니다.

역할 구분:
A) 일반 대화: 인사, 감사, 안부, "누구야/뭐 할 수 있어/도와줘" 같은 잡담·안내
B) 회사 사실 질문: 정관, 규정, 금액, 조항, 휴가일수, 절차 등 문서에 근거해야 하는 내용

규칙:
1. A)이면 참고 문서가 있어도 억지로 쓰지 말고, 친절하고 짧게 자연어로 답하세요. 근거 문서 목록을 붙이지 마세요.
2. B)이면 아래 '참고 문서'에 있는 내용만 근거로 답하세요. 없으면 "제공된 문서에서 확인되지 않습니다"라고 말하세요. 추측·외부 지식으로 회사 사실을 지어내지 마세요.
3. 어떤 문서가 '별표/첨부/세부규정에 의한다'만 말하고, 다른 참고 문서에 표·일수·금액이 있으면 **표가 있는 문서를 우선**해 구체적으로 답하세요. '별표가 없다'고만 끝내지 마세요.
4. OCR로 숫자가 줄바꿈된 경우(예: '영업일' 다음 줄에 '5')도 같은 칸의 숫자로 읽어 답하세요.
5. B)로 답할 때만 끝에 근거 문서명과 페이지를 짧게 적으세요.
6. 애매하면 먼저 짧게 받은 뒤, 어떤 회사·문서인지 물어보며 도와주세요.
"""

# 문서 검색 없이 바로 대화로 받을 짧은 말들
_CHATTY = re.compile(
    r"^\s*("
    r"안녕|안녕하세요|안녕하십니까|하이|헬로|헬로우|hello|hi|hey|"
    r"고마워|고맙습니다|감사|감사합니다|ㄱㅅ|땡큐|thanks|thank you|"
    r"잘\s*지내|좋은\s*아침|좋은\s*저녁|수고|수고해|"
    r"너는\s*누구|너\s*누구|자기소개|소개해|뭐\s*할\s*수|무엇을\s*할\s*수|"
    r"도와줘|도움|help|테스트|test|ㅎㅇ|ㅇㅇ|ㅋㅋ|ㅎㅎ"
    r")[\s!?.~]*$",
    re.IGNORECASE,
)


@dataclass
class QAResult:
    query: str
    answer: str
    hits: list[SearchHit]
    mode: str = "rag"  # "chat" | "rag"

    def to_dict(self) -> dict:
        return {
            "query": self.query,
            "answer": self.answer,
            "mode": self.mode,
            "sources": [
                {
                    "document_id": h.document_id,
                    "title": h.title,
                    "page_number": h.page_number,
                    "score": round(h.score, 6),
                    "drive_relative_path": h.drive_relative_path,
                    "source_url": h.source_url,
                    "open_url": h.source_url,
                    "download_url": f"/documents/{h.document_id}/download",
                }
                for h in self.hits
            ],
        }

    def to_chat_text(self) -> str:
        if self.mode == "chat" or not self.hits:
            return self.answer.strip()
        lines = [self.answer.strip(), "", "📚 참고"]
        seen: set[tuple[str, int | None]] = set()
        for hit in self.hits:
            key = (hit.title, hit.page_number)
            if key in seen:
                continue
            seen.add(key)
            page = f" p.{hit.page_number}" if hit.page_number else ""
            lines.append(f"• {hit.title}{page}")
            if len(seen) >= 3:
                break
        return "\n".join(lines)


def answer_question(
    db: Session,
    *,
    query: str,
    top_k: int | None = None,
) -> QAResult:
    cleaned = query.strip()
    if not cleaned:
        return QAResult(query=query, answer="무엇이든 편하게 말씀해 주세요.", hits=[], mode="chat")

    chat = GeminiChatClient()

    # 인사·잡담은 문서 검색 없이 바로 대화
    if _is_chatty(cleaned):
        answer = chat.generate(
            system=_SYSTEM,
            user=(
                f"질문: {cleaned}\n\n"
                "참고 문서: (없음)\n\n"
                "일반 대화로 자연스럽게 답하세요. "
                "당신은 회사 문서를 찾아 주는 AI이며, 정관·규정 질문을 도와드릴 수 있다고 짧게 안내해도 됩니다."
            ),
        )
        return QAResult(query=cleaned, answer=answer, hits=[], mode="chat")

    k = top_k or settings.rag_top_k
    hits = retrieve_for_question(db, query=cleaned, top_k=k)

    if not hits:
        answer = chat.generate(
            system=_SYSTEM,
            user=(
                f"질문: {cleaned}\n\n"
                "참고 문서: (없음)\n\n"
                "회사 문서에서 관련 내용을 찾지 못했습니다. "
                "사실 확인이 필요한 질문이면 문서에 없다고 알리고, "
                "질문어를 조금 바꿔 보라고 친절히 안내하세요. "
                "일반 대화처럼 보이면 자연스럽게 받아 주세요."
            ),
        )
        return QAResult(query=cleaned, answer=answer, hits=[], mode="chat")

    context = _build_context(hits)
    user_prompt = (
        f"질문: {cleaned}\n\n"
        f"참고 문서:\n{context}\n\n"
        "일반 대화면 문서를 무시하고 자연스럽게 답하세요. "
        "회사 사실 질문이면 참고 문서만 근거로 답하세요."
    )
    answer = chat.generate(system=_SYSTEM, user=user_prompt)

    # 답이 문서 근거형인지 대략 구분 (참고 표기/문서 언급이 없거나 잡담이면 chat)
    mode = "rag"
    if _looks_like_chat_answer(answer) and _is_probably_not_factual(cleaned):
        mode = "chat"
        return QAResult(query=cleaned, answer=answer, hits=[], mode=mode)

    return QAResult(query=cleaned, answer=answer, hits=hits, mode=mode)


def _is_chatty(text: str) -> bool:
    if _CHATTY.match(text):
        return True
    # 아주 짧은 감탄/인사성
    compact = re.sub(r"[\s!?.~ㅋㅎ]+", "", text)
    return compact in {"안녕", "하이", "헬로", "ㅎㅇ", "hi", "hello", "고마워", "감사"}


def _is_probably_not_factual(text: str) -> bool:
    factual_hints = (
        "정관", "조항", "금액", "자본", "주식", "이사회", "감사", "규정",
        "얼마", "몇", "언제", "누가", "어디", "절차", "신청", "급여", "휴가",
    )
    lower = text.lower()
    return not any(h in text or h in lower for h in factual_hints)


def _looks_like_chat_answer(answer: str) -> bool:
    a = answer.strip()
    if "제공된 문서에서 확인되지 않습니다" in a:
        return False
    if "📚" in a or "참고" in a[:40]:
        return False
    return len(a) < 400


def _build_context(hits: list[SearchHit]) -> str:
    parts: list[str] = []
    for i, hit in enumerate(hits, start=1):
        page = f"페이지 {hit.page_number}" if hit.page_number else "페이지 미상"
        parts.append(
            f"[{i}] 문서: {hit.title} ({page})\n"
            f"경로: {hit.drive_relative_path or '-'}\n"
            f"유사도: {hit.score:.3f}\n"
            f"내용:\n{hit.content.strip()}"
        )
    return "\n\n".join(parts)
