"""Synthetic data generator (F-01-T10). Every value is invented; nothing comes from the current
application. Names come from Faker; mobile numbers use the 90000 prefix so they are recognisable as
test numbers.

Later features add their own generators here (patients F-06, bills F-11, stock F-14).
"""

from dataclasses import dataclass, field

from faker import Faker
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.permissions import PERMISSIONS
from app.core.security import hash_password
from app.modules.access.defaults import seed_roles, sync_permissions
from app.modules.access.models import AppUser, Permission, Role, RolePermission, UserBranch, UserRole
from app.modules.org.models import Branch, Organisation

__all__ = ["Synthetic", "SyntheticWorld", "sync_permissions"]


@dataclass
class SyntheticWorld:
    organisation: Organisation
    branches: list[Branch]
    users: dict[str, AppUser] = field(default_factory=dict)
    roles: dict[str, Role] = field(default_factory=dict)


class Synthetic:
    def __init__(self, db: Session, seed: int = 1234) -> None:
        self.db = db
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)
        self._seed = seed % 100
        self._mobile = 0

    def mobile(self) -> str:
        """90000 + two seed digits + a three-digit counter: unique per generator seed."""
        self._mobile += 1
        return f"90000{self._seed:02d}{self._mobile:03d}"

    def organisation(self, code: str) -> Organisation:
        org = Organisation(code=code, name=f"{self.fake.last_name()} Skin Studio {code}")
        self.db.add(org)
        self.db.flush()
        return org

    def branch(self, org: Organisation, code: str) -> Branch:
        branch = Branch(
            organisation_id=org.id,
            code=code,
            name=f"{self.fake.city()} Clinic {code}",
            address=self.fake.address(),
            phone=self.mobile(),
        )
        self.db.add(branch)
        self.db.flush()
        return branch

    def role(self, org: Organisation, code: str, permissions: list[str]) -> Role:
        role = Role(organisation_id=org.id, code=code, name=code.replace("_", " ").title())
        self.db.add(role)
        self.db.flush()
        perm_ids = {p.code: p.id for p in self.db.query(Permission).filter(Permission.code.in_(permissions))}
        for code_ in permissions:
            self.db.add(
                RolePermission(organisation_id=org.id, role_id=role.id, permission_id=perm_ids[code_])
            )
        self.db.flush()
        return role

    def grant(self, role: Role, permissions: list[str]) -> None:
        """Give ``role`` each of ``permissions`` it does not hold yet."""
        held = set(
            self.db.scalars(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )
        )
        perm_ids = {p.code: p.id for p in self.db.query(Permission).filter(Permission.code.in_(permissions))}
        for code in permissions:
            if code not in held:
                self.db.add(
                    RolePermission(
                        organisation_id=role.organisation_id, role_id=role.id, permission_id=perm_ids[code]
                    )
                )
        self.db.flush()

    def user(
        self,
        org: Organisation,
        username: str,
        password: str,
        *,
        roles: list[Role],
        branches: list[Branch],
        all_branches: bool = False,
    ) -> AppUser:
        user = AppUser(
            organisation_id=org.id,
            username=username,
            full_name=self.fake.name(),
            mobile=self.mobile(),
            password_hash=hash_password(password),
            all_branches=all_branches,
        )
        self.db.add(user)
        self.db.flush()
        for role in roles:
            self.db.add(UserRole(organisation_id=org.id, user_id=user.id, role_id=role.id))
        for i, branch in enumerate(branches):
            self.db.add(
                UserBranch(organisation_id=org.id, user_id=user.id, branch_id=branch.id, is_default=i == 0)
            )
        self.db.flush()
        return user

    def world(self, org_code: str, *, password: str, branch_count: int = 2) -> SyntheticWorld:
        """An organisation with branches, the six seeded roles, an admin (every permission, all
        branches) and a front-desk user per branch."""
        sync_permissions(self.db)
        org = self.organisation(org_code)
        branches = [self.branch(org, f"{org_code}{i + 1}") for i in range(branch_count)]
        # The six seeded roles with their defaults, as a new organisation gets them (F-02-T03).
        roles: dict[str, Role] = dict(seed_roles(self.db, org.id))
        admin_role = roles["admin"]
        # Tests of any feature act as an administrator who holds every permission.
        self.grant(admin_role, list(PERMISSIONS))
        roles["front_desk"] = self.role(org, "front_desk", [])
        world = SyntheticWorld(org, branches, roles=roles)
        world.users["admin"] = self.user(
            org,
            f"{org_code.lower()}.admin",
            password,
            roles=[admin_role],
            branches=branches,
            all_branches=True,
        )
        for b in branches:
            world.users[f"desk_{b.code}"] = self.user(
                org, f"{b.code.lower()}.desk", password, roles=[roles["front_desk"]], branches=[b]
            )
        return world

    def notifications(self, world: SyntheticWorld, user: AppUser) -> int:
        """Invented bell notifications for ``user`` (F-21), one of them already read, so the bell
        can be seen with data before the features that raise real ones exist. Returns how many."""
        from datetime import UTC, datetime

        from app.modules.notifications.service import notify

        branch = world.branches[0]
        made = []
        for kind, title, link in (
            ("approval_waiting", "A discount approval is waiting (invented)", "/admin/users"),
            ("low_stock", "An invented medicine is running low", None),
            ("report_ready", "The invented monthly report is ready", None),
        ):
            made += notify(
                self.db,
                organisation_id=world.organisation.id,
                branch_id=branch.id,
                kind=kind,
                title=title,
                user_ids=[user.id],
                link=link,
            )
        made[-1].read_at = datetime.now(UTC)
        self.db.flush()
        return len(made)
