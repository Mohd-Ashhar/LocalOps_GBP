from localops.api.routes import assistants, clients, evidence, figures, google, operations, session, work_items

ROUTERS = [
    session.router,
    clients.router,
    google.router,
    evidence.router,
    work_items.router,
    figures.router,
    operations.router,
    assistants.router,
]
