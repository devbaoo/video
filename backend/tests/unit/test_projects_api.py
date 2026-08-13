from app.models.project import Project


def test_list_projects_empty(client):
    response = client.get("/projects")
    assert response.status_code == 200
    assert response.json() == []


def test_list_projects_returns_created_projects(client, db_session):
    db_session.add_all([
        Project(name="Series A", series_name=None),
        Project(name="Series B", series_name="B"),
    ])
    db_session.commit()

    response = client.get("/projects")

    assert response.status_code == 200
    body = response.json()
    assert [p["name"] for p in body] == ["Series A", "Series B"]


def test_create_project_via_api(client):
    response = client.post("/projects", json={"name": "New Project", "series_name": "S1"})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "New Project"
    assert body["series_name"] == "S1"
