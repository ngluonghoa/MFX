"""Explicit foreground GitHub transport for the single-writer control ref.

No scheduler, no redirects, no force updates, no main/ledger/Drive mutations.
The caller supplies a scoped token from the authorized gateway environment.
"""
import base64
import json
from http.client import HTTPSConnection
from tools.mfx_writer_controller import require
from tools.mfx_writer_gitref import GitRefStore, PATH, REF, REPO, SHA


class GitHubRequest:
    def __init__(self, token):
        require(isinstance(token, str) and bool(token.strip())
                and not any(ch in token for ch in "\r\n"), "WRITER_AUTH")
        self._token = token

    def __call__(self, method, path, body=None):
        require(method in {"GET", "POST", "PATCH"} and path.startswith("/")
                and not path.startswith("//") and not any(ch in path for ch in "\r\n"),
                "WRITER_HTTP_PATH")
        allowed_get = (path == "/git/ref/heads/"+REF
                       or (path.startswith("/git/commits/") and is_sha(path.removeprefix("/git/commits/")))
                       or (path.startswith("/contents/"+PATH+"?ref=")
                           and is_sha(path.removeprefix("/contents/"+PATH+"?ref="))))
        allowed_post = path in {"/git/trees", "/git/commits"}
        allowed_patch = (path == "/git/refs/heads/"+REF and isinstance(body, dict)
                         and set(body) == {"sha", "force"} and is_sha(body["sha"])
                         and body["force"] is False)
        require((method == "GET" and allowed_get and body is None)
                or (method == "POST" and allowed_post)
                or (method == "PATCH" and allowed_patch), "WRITER_HTTP_SCOPE")
        headers = {"Accept": "application/vnd.github+json",
                   "Authorization": "Bearer " + self._token,
                   "User-Agent": "MFX-writer-controller",
                   "Content-Type": "application/json"}
        conn = HTTPSConnection("api.github.com", timeout=30)
        try:
            conn.request(method, "/repos/"+REPO+path,
                         None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            return response.status, json.load(response)
        finally:
            conn.close()


def is_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


class GitHubControlAPI:
    def __init__(self, request):
        self.request = request

    def _call(self, method, path, body=None, expected=200):
        status, result = self.request(method, path, body)
        require(status == expected and isinstance(result, dict),
                "WRITER_HTTP_"+str(status))
        return result

    def get(self, kind, *args):
        if kind == "ref":
            require(args == (REF,), "WRITER_REF_SCOPE")
            result = self._call("GET", "/git/ref/heads/"+REF)
            require(result.get("ref") == "refs/heads/"+REF
                    and result.get("object", {}).get("type") == "commit",
                    "WRITER_REF_TYPE")
            return result["object"]["sha"]
        require(kind == "file" and len(args) == 2 and is_sha(args[0])
                and args[1] == PATH, "WRITER_FILE_SCOPE")
        result = self._call("GET", "/contents/"+PATH+"?ref="+args[0])
        require(result.get("type") == "file" and result.get("path") == PATH
                and result.get("encoding") == "base64", "WRITER_FILE_TYPE")
        return base64.b64decode("".join(result["content"].split()), validate=True).decode("utf-8")

    def create_tree(self, path, raw):
        require(path == PATH and isinstance(raw, str), "WRITER_TREE_SCOPE")
        result = self._call("POST", "/git/trees", {
            "tree": [{"path": PATH, "mode": "100644", "type": "blob", "content": raw}]
        }, expected=201)
        return result["sha"]

    def create_commit(self, tree, parent):
        require(is_sha(tree) and is_sha(parent), "WRITER_COMMIT_SCOPE")
        result = self._call("POST", "/git/commits", {
            "message": "MFX foreground writer control state [skip ci]",
            "tree": tree, "parents": [parent]
        }, expected=201)
        require(result.get("tree", {}).get("sha") == tree
                and [p["sha"] for p in result.get("parents", [])] == [parent],
                "WRITER_COMMIT_PARENT")
        return result["sha"]

    def advance_ref(self, ref, expected, candidate, force):
        require(ref == REF and is_sha(expected) and is_sha(candidate)
                and force is False and candidate != expected, "WRITER_UPDATE_SCOPE")
        commit = self._call("GET", "/git/commits/"+candidate)
        require(commit.get("sha") == candidate
                and [p["sha"] for p in commit.get("parents", [])] == [expected],
                "WRITER_DIRECT_CHILD")
        if self.get("ref", REF) != expected:
            return False
        status, result = self.request("PATCH", "/git/refs/heads/"+REF,
                                      {"sha": candidate, "force": False})
        if status in (409, 422) and self.get("ref", REF) != expected:
            return False
        require(status == 200 and isinstance(result, dict)
                and result.get("ref") == "refs/heads/"+REF
                and result.get("object", {}).get("sha") == candidate,
                "WRITER_UPDATE_UNCERTAIN_"+str(status))
        return True

    def store(self):
        return GitRefStore(self.get, self.create_tree, self.create_commit, self.advance_ref)
