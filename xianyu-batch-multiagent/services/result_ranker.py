from typing import Any, Dict, Iterable, List


class ResultRanker:
    """Rank validated candidates first, then preserve failed candidates as fallback."""

    def rank(
        self, candidates: Iterable[Dict[str, Any]], top_k: int
    ) -> List[Dict[str, Any]]:
        if not isinstance(top_k, int) or top_k <= 0:
            raise ValueError("topK must be a positive integer")

        rows = [dict(candidate) for candidate in candidates]
        rows.sort(key=self._sort_key)
        results = rows[:top_k]
        for index, result in enumerate(results, start=1):
            result["rank"] = index
        return results

    @staticmethod
    def _sort_key(candidate: Dict[str, Any]):
        source_rank = int(
            candidate.get("source_candidate_rank") or candidate.get("rank") or 0
        )
        if candidate.get("validation_status") == "validated":
            return (0, -float(candidate.get("similarity_score") or 0), source_rank)
        return (1, 0, source_rank)
