"""Who pays for the questions to the AI: the team, when they use the token of Meadas. And what the
managers of a team hear about its own token.

`llm` only asks the AI, and knows nothing of teams and bills. So it asks `ai.payer`, which is set
here. Every program that asks the AI for a person has to import this module, else `llm` refuses."""

from sqlalchemy.orm import Session

from app.domain.models import Team
from app.llm import ai
from app.services import costs, prices, team_ai, teams


class TeamPayer(ai.Payer):
    def prices(self, db: Session, asker: ai.Asker, model: str) -> tuple[int, int]:
        if asker.team_id:
            costs.check_ai(db, db.get_one(Team, asker.team_id), asker.user_id)
        return prices.of_model(db, model)

    def paid(self, team_id: str) -> None:
        teams.look_at_costs(team_id)

    def refused(self, team_id: str) -> None:
        team_ai.refused(team_id)

    def accepted(self, team_id: str) -> None:
        team_ai.accepted(team_id)


ai.payer = TeamPayer()
