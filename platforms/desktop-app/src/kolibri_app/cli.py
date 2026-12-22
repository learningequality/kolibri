import click

from kolibri.utils.cli import main

SERVER_COMMANDS = ("start", "stop", "restart", "services")


@click.pass_context
def _use_the_app(ctx):
    raise click.ClickException(
        f"`kolibri {ctx.info_name}` is not available in this version of Kolibri. "
        "Use the Kolibri app to start and stop Kolibri instead."
    )


for name in SERVER_COMMANDS:
    main.add_command(
        click.Command(
            name,
            callback=_use_the_app,
            hidden=True,
            add_help_option=False,
            context_settings={"ignore_unknown_options": True, "allow_extra_args": True},
        )
    )
