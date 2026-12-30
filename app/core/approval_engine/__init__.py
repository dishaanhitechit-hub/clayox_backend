"""One approval process for every business document.

It knows a document's type, project, department, amount and requester, and never
what a requisition or a purchase order is. Modules call service.submit().

    workflows.py    setup: who must approve what
    resolver.py     finds the people for a level
    progress.py     when is a level complete?
    service.py      running approvals and decisions
    delegations.py  cover while someone is away
"""
