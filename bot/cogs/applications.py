"""Applications (анкеты): a form of up to five questions, DMed as a modal, reviewed with buttons."""

from __future__ import annotations

import json

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils import COLOR, ERROR_COLOR, ROLE_HINT, SUCCESS_COLOR, embed, now

ANSWER_PREFIX = "app:"
MAX_QUESTIONS = 5
MAX_QUESTION_LENGTH = 45


class ApplicationModal(discord.ui.Modal):
    """One input per question. Labels are fixed, the questions are passed as placeholders."""

    def __init__(self, form_id: int, name: str, questions: list[str], suggestion: bool = False) -> None:
        super().__init__(title=f"{'Предложение' if suggestion else 'Анкета'}: {name}"[:45])
        self.form_id = form_id
        self.questions = questions
        for index, question in enumerate(questions):
            self.add_item(
                discord.ui.TextInput(
                    label=f"{index + 1}. {question}"[:MAX_QUESTION_LENGTH],
                    style=discord.TextStyle.paragraph,
                    max_length=700,
                    required=True,
                )
            )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        cog: Applications = interaction.client.get_cog("Applications")  # type: ignore[assignment]
        answers = [item.value.strip() for item in self.children]
        await cog.submit(interaction, self.form_id, self.questions, answers)


class Applications(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @staticmethod
    def parse_questions(raw: str) -> list[str]:
        return [part.strip() for part in raw.split("|") if part.strip()]

    async def submit(
        self, interaction: discord.Interaction, form_id: int, questions: list[str], answers: list[str]
    ) -> None:
        form = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT * FROM forms WHERE id = ? AND guild_id = ?", (form_id, interaction.guild_id)
        )
        if form is None:
            await interaction.response.send_message("Эта анкета больше не существует.", ephemeral=True)
            return

        pending = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT id FROM applications WHERE form_id = ? AND user_id = ? AND status = 'pending'",
            (form_id, interaction.user.id),
        )
        if pending:
            await interaction.response.send_message("Твоя заявка уже ждёт рассмотрения.", ephemeral=True)
            return

        payload = json.dumps({"questions": questions, "answers": answers}, ensure_ascii=False)
        await interaction.response.defer(ephemeral=True)
        application_id = await self.bot.db.insert(  # type: ignore[attr-defined]
            "INSERT INTO applications (guild_id, form_id, user_id, answers, created_at) VALUES (?, ?, ?, ?, ?)",
            (interaction.guild_id, form_id, interaction.user.id, payload, now()),
        )
        noun = "Предложение" if form["kind"] == "suggestion" else "Заявка"
        await interaction.followup.send(f"{noun} отправлено, ответ придёт в личные сообщения.", ephemeral=True)

        review_channel = interaction.guild.get_channel(form["review_channel"]) if form["review_channel"] else None
        if not isinstance(review_channel, discord.TextChannel):
            return
        lines = [f"**{index + 1}. {questions[index]}**\n{answers[index]}" for index in range(len(questions))]
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label="Принять", style=discord.ButtonStyle.success, custom_id=f"{ANSWER_PREFIX}accept:{application_id}"
            )
        )
        view.add_item(
            discord.ui.Button(
                label="Отклонить", style=discord.ButtonStyle.danger, custom_id=f"{ANSWER_PREFIX}deny:{application_id}"
            )
        )
        message = await review_channel.send(
            embed=embed(
                f"{noun} #{application_id} · {form['name']}",
                f"От {interaction.user.mention} (`{interaction.user.id}`)\n\n" + "\n\n".join(lines),
                color=COLOR,
            ),
            view=view,
        )
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE applications SET review_message = ? WHERE id = ?", (message.id, application_id)
        )

    # ---------- forms management ----------

    form = app_commands.Group(
        name="form",
        description="Анкеты",
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @form.command(name="create", description="Создать анкету или форму предложений")
    @app_commands.describe(
        name="Короткое имя формы",
        channel="Куда приходят заявки",
        questions="Вопросы через |, от 1 до 5",
        description="Что это за набор",
        kind="Анкета (с ролью) или предложение (свободный текст)",
        role="Роль, которая выдаётся после принятия",
    )
    @app_commands.choices(
        kind=[
            app_commands.Choice(name="анкета", value="application"),
            app_commands.Choice(name="предложение", value="suggestion"),
        ]
    )
    async def form_create(
        self,
        interaction: discord.Interaction,
        name: str,
        channel: discord.TextChannel,
        questions: str,
        description: str = "",
        kind: app_commands.Choice[str] | None = None,
        role: discord.Role | None = None,
    ) -> None:
        parsed = self.parse_questions(questions)
        if not 1 <= len(parsed) <= MAX_QUESTIONS:
            await interaction.response.send_message("Нужно от 1 до 5 вопросов через `|`.", ephemeral=True)
            return
        if any(len(question) > MAX_QUESTION_LENGTH for question in parsed):
            await interaction.response.send_message(
                f"Каждый вопрос не длиннее {MAX_QUESTION_LENGTH} символов.", ephemeral=True
            )
            return
        if role is not None and interaction.guild and interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать {role.mention}. {ROLE_HINT}", ephemeral=True)
            return

        kind_value = kind.value if kind else "application"
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO forms (guild_id, name, description, questions, kind, role_id, review_channel, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (guild_id, name) DO UPDATE SET description = excluded.description, "
            "questions = excluded.questions, kind = excluded.kind, role_id = excluded.role_id, "
            "review_channel = excluded.review_channel",
            (
                interaction.guild_id,
                name.lower(),
                description,
                json.dumps(parsed, ensure_ascii=False),
                kind_value,
                role.id if role else None,
                channel.id,
                now(),
            ),
        )
        title = "Форма предложений сохранена" if kind_value == "suggestion" else "Анкета сохранена"
        await interaction.response.send_message(
            embed=embed(
                title,
                f"**{name}**\nЗаявки: {channel.mention}\nРоль: {role.mention if role else 'нет'}\n"
                f"Вопросов: {len(parsed)}\nПоказать кнопку: `/form panel {name}`",
                color=SUCCESS_COLOR,
            ),
            ephemeral=True,
        )

    @form.command(name="delete", description="Удалить анкету")
    async def form_delete(self, interaction: discord.Interaction, name: str) -> None:
        removed = await self.bot.db.execute(  # type: ignore[attr-defined]
            "DELETE FROM forms WHERE guild_id = ? AND name = ?", (interaction.guild_id, name.lower())
        )
        await interaction.response.send_message("Анкета удалена." if removed else "Такой анкеты нет.", ephemeral=True)

    @form.command(name="list", description="Список анкет и форм предложений")
    async def form_list(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT name, questions, kind, role_id FROM forms WHERE guild_id = ? ORDER BY name",
            (interaction.guild_id,),
        )
        if not rows:
            await interaction.response.send_message("Анкет ещё нет.", ephemeral=True)
            return
        lines = []
        for row in rows:
            questions = json.loads(row["questions"])
            role = interaction.guild.get_role(row["role_id"]) if row["role_id"] and interaction.guild else None
            kind = "предложение" if row["kind"] == "suggestion" else "анкета"
            lines.append(
                f"**{row['name']}** ({kind}) — вопросов {len(questions)}, роль {role.mention if role else 'нет'}"
            )
        await interaction.response.send_message(embed=embed("Формы", "\n".join(lines)), ephemeral=True)

    @form.command(name="panel", description="Опубликовать кнопку «Заполнить анкету» или «Написать предложение»")
    async def form_panel(self, interaction: discord.Interaction, name: str, channel: discord.TextChannel | None = None) -> None:
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT id, description, questions, kind FROM forms WHERE guild_id = ? AND name = ?",
            (interaction.guild_id, name.lower()),
        )
        if row is None:
            await interaction.response.send_message("Такой анкеты нет.", ephemeral=True)
            return

        target = channel or interaction.channel
        if not isinstance(target, discord.TextChannel):
            await interaction.response.send_message("Нужен текстовый канал.", ephemeral=True)
            return

        suggestion = row["kind"] == "suggestion"
        await interaction.response.defer(ephemeral=True)
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label="Написать предложение" if suggestion else "Заполнить анкету",
                style=discord.ButtonStyle.primary,
                custom_id=f"{ANSWER_PREFIX}open:{row['id']}",
            )
        )
        questions = len(json.loads(row["questions"]))
        await target.send(
            embed=embed(
                f"{'Ваши предложения' if suggestion else 'Анкета'}: {name}",
                (row["description"] + "\n\n" if row["description"] else "") + f"Вопросов: {questions}",
            ),
            view=view,
        )
        await interaction.followup.send("Кнопка опубликована.", ephemeral=True)

    @form.command(name="pending", description="Заявки и предложения на рассмотрении")
    async def form_pending(self, interaction: discord.Interaction, name: str | None = None) -> None:
        sql = (
            "SELECT a.id, a.user_id, f.name, f.kind FROM applications a JOIN forms f ON f.id = a.form_id "
            "WHERE a.guild_id = ? AND a.status = 'pending'"
        )
        params: list[object] = [interaction.guild_id]
        if name:
            sql += " AND f.name = ?"
            params.append(name.lower())
        rows = await self.bot.db.fetchall(sql + " ORDER BY a.id", params)  # type: ignore[attr-defined]
        if not rows:
            await interaction.response.send_message("Очередь пуста.", ephemeral=True)
            return
        lines = [
            f"#{row['id']} · {row['name']} ({'предложение' if row['kind'] == 'suggestion' else 'анкета'}) · "
            f"<@{row['user_id']}>"
            for row in rows[:30]
        ]
        await interaction.response.send_message(embed=embed("Заявки", "\n".join(lines)), ephemeral=True)

    # ---------- reviewing ----------

    async def review(self, interaction: discord.Interaction, application_id: int, accept: bool) -> None:
        application = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT a.*, f.kind, f.role_id FROM applications a JOIN forms f ON f.id = a.form_id "
            "WHERE a.id = ? AND a.guild_id = ?",
            (application_id, interaction.guild_id),
        )
        if application is None:
            await interaction.response.send_message("Заявка не найдена.", ephemeral=True)
            return
        if application["status"] != "pending":
            await interaction.response.send_message("Заявка уже рассмотрена.", ephemeral=True)
            return

        suggestion = application["kind"] == "suggestion"
        noun = "Предложение" if suggestion else "Заявка"
        status = "accepted" if accept else "denied"
        await interaction.response.defer()
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE applications SET status = ?, reviewer_id = ?, reviewed_at = ? WHERE id = ?",
            (status, interaction.user.id, now(), application_id),
        )

        role_text = ""
        if accept and not suggestion:
            role = interaction.guild.get_role(application["role_id"]) if application["role_id"] else None
            member = interaction.guild.get_member(application["user_id"])
            if role is not None and member is not None:
                try:
                    await member.add_roles(role, reason=f"Заявка #{application_id}")
                    role_text = f", выдана роль {role.mention}"
                except discord.HTTPException:
                    role_text = ", роль выдать не удалось"

        await interaction.edit_original_response(
            embed=embed(
                f"{noun} #{application_id} · {'принято' if accept else 'отклонено'}",
                f"Рассмотрел: {interaction.user.mention}{role_text}",
                color=SUCCESS_COLOR if accept else ERROR_COLOR,
            ),
            view=None,
        )

        try:
            user = await self.bot.fetch_user(application["user_id"])
            await user.send(
                embed=embed(
                    f"{noun} рассмотрено",
                    f"На сервере **{interaction.guild.name}** твоё "
                    f"{'предложение' if suggestion else 'заявка'} "
                    f"{'принято' if accept else 'отклонено'}.",
                    color=SUCCESS_COLOR if accept else ERROR_COLOR,
                )
            )
        except discord.HTTPException:
            pass

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if not custom_id.startswith(ANSWER_PREFIX) or interaction.guild is None:
            return

        action, _, payload = custom_id[len(ANSWER_PREFIX) :].partition(":")
        if not payload.isdigit():
            return
        target = int(payload)

        if action == "open":
            form = await self.bot.db.fetchone(  # type: ignore[attr-defined]
                "SELECT name, questions, kind FROM forms WHERE id = ? AND guild_id = ?",
                (target, interaction.guild.id),
            )
            if form is None:
                await interaction.response.send_message("Анкета больше не существует.", ephemeral=True)
                return
            await interaction.response.send_modal(
                ApplicationModal(
                    target, form["name"], json.loads(form["questions"]), form["kind"] == "suggestion"
                )
            )
        elif action in ("accept", "deny"):
            if not interaction.user.guild_permissions.manage_guild:
                await interaction.response.send_message("Рассматривать заявки может менеджер сервера.", ephemeral=True)
                return
            await self.review(interaction, target, action == "accept")


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Applications(bot))
