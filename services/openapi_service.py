"""Spécification OpenAPI 3.0.3 complète pour l'API REST OrientaCM."""

from __future__ import annotations

from typing import Any


def build_openapi_spec(server_url: str = "http://localhost:5000") -> dict[str, Any]:
    """Construit le schéma OpenAPI 3.0.3 de tous les endpoints REST OrientaCM."""
    auth_security = [{"bearerAuth": []}, {"cookieAuth": []}]

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "ScoGuide API — Orientation Scolaire & Post-Bac Cameroun",
            "version": "2.0.0",
            "description": (
                "API REST officielle de ScoGuide : moteur neuro-symbolique XAI d'orientation, "
                "assistant IA conversationnel RAG, 11 Universités d'État, 413 IPES MINESUP, "
                "concours, gestion des utilisateurs et historique des conversations."
            ),
        },
        "servers": [
            {
                "url": server_url.rstrip("/"),
                "description": "Serveur ScoGuide actif",
            }
        ],
        "tags": [
            {
                "name": "Authentification",
                "description": "Inscription, connexion, déconnexion et gestion du profil utilisateur.",
            },
            {
                "name": "Historique des Conversations",
                "description": "Consultation, création, renommage et suppression des conversations sauvegardées.",
            },
            {
                "name": "Gestion des Utilisateurs (Admin)",
                "description": "Administration complète des comptes utilisateurs (réservé au rôle `admin`).",
            },
            {
                "name": "Chat & Orientation",
                "description": "Conversation multi-tours avec l'agent RAG d'orientation post-Terminale.",
            },
            {
                "name": "Recherche & IPES",
                "description": "Recherche multicritères sur les 413 IPES, passages RAG et fiches détaillées.",
            },
            {
                "name": "Système & Métadonnées",
                "description": "Santé du service, référentiels géographiques, diplômes et domaines.",
            },
        ],
        "paths": {
            # --- Authentification ---
            "/api/auth/register": {
                "post": {
                    "tags": ["Authentification"],
                    "summary": "Créer un compte utilisateur",
                    "description": (
                        "Inscrit un nouvel utilisateur et ouvre immédiatement sa session (cookie + token Bearer). "
                        "Le tout premier compte créé sur la plateforme reçoit automatiquement le rôle `admin`."
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/RegisterRequest"},
                                "example": {
                                    "full_name": "Amina Ndongo",
                                    "email": "amina@example.cm",
                                    "password": "password123",
                                    "bac_series": "Terminale D",
                                },
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Compte créé et session ouverte",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/AuthResponse"}
                                }
                            },
                        },
                        "400": {
                            "description": "Données invalides",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                        "409": {
                            "description": "Adresse e-mail déjà utilisée",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                }
            },
            "/api/auth/login": {
                "post": {
                    "tags": ["Authentification"],
                    "summary": "Se connecter",
                    "description": "Authentifie un utilisateur et retourne ses informations ainsi qu'un token Bearer.",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/LoginRequest"},
                                "example": {
                                    "email": "amina@example.cm",
                                    "password": "password123",
                                },
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Connexion réussie",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/AuthResponse"}}},
                        },
                        "401": {
                            "description": "Identifiants invalides",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                        "403": {
                            "description": "Compte désactivé",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                }
            },
            "/api/auth/logout": {
                "post": {
                    "tags": ["Authentification"],
                    "summary": "Se déconnecter",
                    "responses": {
                        "200": {
                            "description": "Session fermée",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {"status": {"type": "string", "example": "logged_out"}},
                                    }
                                }
                            },
                        }
                    },
                }
            },
            "/api/auth/me": {
                "get": {
                    "tags": ["Authentification"],
                    "summary": "Profil de l'utilisateur connecté",
                    "security": auth_security,
                    "responses": {
                        "200": {
                            "description": "Profil utilisateur",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UserEnvelope"}}},
                        },
                        "401": {
                            "description": "Non authentifié",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                },
                "patch": {
                    "tags": ["Authentification"],
                    "summary": "Mettre à jour son propre profil",
                    "security": auth_security,
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/UpdateProfileRequest"},
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Profil mis à jour",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UserEnvelope"}}},
                        },
                        "400": {
                            "description": "Erreur de validation",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                        "401": {
                            "description": "Non authentifié",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                },
            },
            # --- Historique des conversations ---
            "/api/conversations": {
                "get": {
                    "tags": ["Historique des Conversations"],
                    "summary": "Lister l'historique des conversations de l'utilisateur connecté",
                    "security": auth_security,
                    "parameters": [
                        {
                            "name": "q",
                            "in": "query",
                            "description": "Recherche par titre ou contenu des messages",
                            "schema": {"type": "string"},
                        },
                        {
                            "name": "limit",
                            "in": "query",
                            "schema": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "Liste des conversations triées par date de mise à jour",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ConversationListResponse"}
                                }
                            },
                        },
                        "401": {
                            "description": "Non authentifié",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                },
                "post": {
                    "tags": ["Historique des Conversations"],
                    "summary": "Créer une nouvelle conversation",
                    "security": auth_security,
                    "requestBody": {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"title": {"type": "string", "example": "Orientation Génie Logiciel"}},
                                }
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Conversation créée",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ConversationEnvelope"}
                                }
                            },
                        },
                        "401": {
                            "description": "Non authentifié",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                },
            },
            "/api/conversations/{conv_id}": {
                "get": {
                    "tags": ["Historique des Conversations"],
                    "summary": "Récupérer une conversation complète et tous ses messages",
                    "security": auth_security,
                    "parameters": [
                        {"name": "conv_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "Conversation avec messages et sources",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ConversationDetailEnvelope"}
                                }
                            },
                        },
                        "401": {"description": "Non authentifié"},
                        "404": {"description": "Conversation introuvable"},
                    },
                },
                "patch": {
                    "tags": ["Historique des Conversations"],
                    "summary": "Renommer une conversation",
                    "security": auth_security,
                    "parameters": [
                        {"name": "conv_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["title"],
                                    "properties": {"title": {"type": "string", "example": "BTS Informatique Douala"}},
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Conversation renommée",
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/ConversationEnvelope"}
                                }
                            },
                        },
                        "400": {"description": "Titre invalide"},
                        "404": {"description": "Conversation introuvable"},
                    },
                },
                "delete": {
                    "tags": ["Historique des Conversations"],
                    "summary": "Supprimer une conversation",
                    "security": auth_security,
                    "parameters": [
                        {"name": "conv_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "Conversation supprimée",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "status": {"type": "string", "example": "deleted"},
                                            "id": {"type": "string"},
                                        },
                                    }
                                }
                            },
                        },
                        "404": {"description": "Conversation introuvable"},
                    },
                },
            },
            # --- Gestion des utilisateurs (Admin) ---
            "/api/users": {
                "get": {
                    "tags": ["Gestion des Utilisateurs (Admin)"],
                    "summary": "Lister tous les utilisateurs",
                    "security": auth_security,
                    "parameters": [
                        {"name": "q", "in": "query", "description": "Filtrer par nom, email ou série", "schema": {"type": "string"}},
                        {"name": "role", "in": "query", "schema": {"type": "string", "enum": ["user", "admin"]}},
                    ],
                    "responses": {
                        "200": {
                            "description": "Liste des utilisateurs",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UserListResponse"}}},
                        },
                        "401": {"description": "Non authentifié"},
                        "403": {"description": "Réservé aux administrateurs"},
                    },
                },
                "post": {
                    "tags": ["Gestion des Utilisateurs (Admin)"],
                    "summary": "Créer un utilisateur",
                    "security": auth_security,
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/AdminCreateUserRequest"},
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Utilisateur créé",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UserEnvelope"}}},
                        },
                        "400": {"description": "Données invalides"},
                        "403": {"description": "Réservé aux administrateurs"},
                        "409": {"description": "E-mail déjà existant"},
                    },
                },
            },
            "/api/users/{user_id}": {
                "get": {
                    "tags": ["Gestion des Utilisateurs (Admin)"],
                    "summary": "Détails d'un utilisateur et liste de ses conversations",
                    "security": auth_security,
                    "parameters": [
                        {"name": "user_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {
                            "description": "Profil utilisateur et historique résumé",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "user": {"$ref": "#/components/schemas/User"},
                                            "conversations": {
                                                "type": "array",
                                                "items": {"$ref": "#/components/schemas/ConversationSummary"},
                                            },
                                        },
                                    }
                                }
                            },
                        },
                        "403": {"description": "Réservé aux administrateurs"},
                        "404": {"description": "Utilisateur introuvable"},
                    },
                },
                "patch": {
                    "tags": ["Gestion des Utilisateurs (Admin)"],
                    "summary": "Modifier un utilisateur (rôle, statut actif, profil, mot de passe)",
                    "security": auth_security,
                    "parameters": [
                        {"name": "user_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/AdminUpdateUserRequest"},
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Utilisateur mis à jour",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/UserEnvelope"}}},
                        },
                        "400": {"description": "Modification refusée (ex: dernier admin actif)"},
                        "403": {"description": "Réservé aux administrateurs"},
                        "404": {"description": "Utilisateur introuvable"},
                    },
                },
                "delete": {
                    "tags": ["Gestion des Utilisateurs (Admin)"],
                    "summary": "Supprimer un utilisateur et ses conversations",
                    "security": auth_security,
                    "parameters": [
                        {"name": "user_id", "in": "path", "required": True, "schema": {"type": "string"}}
                    ],
                    "responses": {
                        "200": {"description": "Utilisateur supprimé"},
                        "400": {"description": "Suppression impossible (compte courant ou dernier admin)"},
                        "403": {"description": "Réservé aux administrateurs"},
                        "404": {"description": "Utilisateur introuvable"},
                    },
                },
            },
            # --- Chat & Recherche ---
            "/api/health": {
                "get": {
                    "tags": ["Système & Métadonnées"],
                    "summary": "État de santé du service",
                    "responses": {
                        "200": {
                            "description": "Service opérationnel",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/HealthResponse"}}},
                        }
                    },
                }
            },
            "/api/metadata": {
                "get": {
                    "tags": ["Système & Métadonnées"],
                    "summary": "Référentiels et métadonnées de filtrage",
                    "responses": {
                        "200": {
                            "description": "Métadonnées chargées",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/MetadataResponse"}}},
                        }
                    },
                }
            },
            "/api/chat": {
                "post": {
                    "tags": ["Chat & Orientation"],
                    "summary": "Envoyer un message à l'agent d'orientation",
                    "description": (
                        "Soumet une question à l'agent RAG. Si l'utilisateur est authentifié, l'échange est "
                        "automatiquement enregistré dans son historique (`conversation_id`)."
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ChatRequest"},
                                "example": {
                                    "message": "Quelles IPES proposent Génie Logiciel en BTS à Douala ?",
                                    "filters": {"ville": "Douala", "diplome": "BTS"},
                                },
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Réponse générée avec sources officielles",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ChatResponse"}}},
                        },
                        "400": {
                            "description": "Requête invalide",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                        "500": {
                            "description": "Erreur interne de l'agent",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                }
            },
            "/api/chat/stream": {
                "post": {
                    "tags": ["Chat & Orientation"],
                    "summary": "Envoyer un message avec réponse en streaming temps réel (SSE)",
                    "description": (
                        "Diffuse la réponse de l'agent mot-à-mot via Server-Sent Events (`text/event-stream`) : "
                        "événements `status` (étapes RAG), `chunk` (`{delta}`), `done` (sources & métadonnées) et `error`."
                    ),
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ChatRequest"},
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Flux SSE (`event: status | chunk | done | error`)",
                            "content": {"text/event-stream": {"schema": {"type": "string"}}},
                        },
                        "400": {
                            "description": "Requête invalide",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
                        },
                    },
                }
            },
            "/api/chat/reset": {
                "post": {
                    "tags": ["Chat & Orientation"],
                    "summary": "Réinitialiser une session temporaire en mémoire",
                    "requestBody": {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ChatResetRequest"},
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Session réinitialisée",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ChatResetResponse"}}},
                        }
                    },
                }
            },
            "/api/search": {
                "get": {
                    "tags": ["Recherche & IPES"],
                    "summary": "Recherche multicritères d'IPES et passages RAG",
                    "parameters": [
                        {"name": "q", "in": "query", "schema": {"type": "string"}, "example": "genie logiciel"},
                        {"name": "region", "in": "query", "schema": {"type": "string"}},
                        {"name": "ville", "in": "query", "schema": {"type": "string"}, "example": "Douala"},
                        {"name": "diplome", "in": "query", "schema": {"type": "string"}, "example": "BTS"},
                        {"name": "domaine", "in": "query", "schema": {"type": "string"}},
                        {"name": "langue", "in": "query", "schema": {"type": "string", "enum": ["français", "anglais", "bilingue"]}},
                        {"name": "limit", "in": "query", "schema": {"type": "integer", "minimum": 1, "maximum": 25, "default": 15}},
                    ],
                    "responses": {
                        "200": {
                            "description": "Résultats structurés et passages RAG",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/SearchResponse"}}},
                        }
                    },
                }
            },
            "/api/ipes/{ipes_id}": {
                "get": {
                    "tags": ["Recherche & IPES"],
                    "summary": "Fiche détaillée d'un IPES",
                    "parameters": [
                        {"name": "ipes_id", "in": "path", "required": True, "schema": {"type": "string"}, "example": "IUC"}
                    ],
                    "responses": {
                        "200": {
                            "description": "Fiche complète de l'IPES",
                            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/IpesDetail"}}},
                        },
                        "404": {"description": "Aucun IPES correspondant trouvé"},
                    },
                }
            },
        },
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "Token signé retourné par `/api/auth/login` ou `/api/auth/register`.",
                },
                "cookieAuth": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "session",
                },
            },
            "schemas": {
                "User": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "full_name": {"type": "string", "example": "Amina Ndongo"},
                        "email": {"type": "string", "format": "email", "example": "amina@example.cm"},
                        "role": {"type": "string", "enum": ["user", "admin"]},
                        "is_active": {"type": "boolean"},
                        "bac_series": {"type": "string", "example": "Terminale D"},
                        "conversation_count": {"type": "integer"},
                        "created_at": {"type": "string", "format": "date-time"},
                        "updated_at": {"type": "string", "format": "date-time"},
                        "last_login_at": {"type": "string", "format": "date-time", "nullable": True},
                    },
                },
                "UserEnvelope": {
                    "type": "object",
                    "properties": {"user": {"$ref": "#/components/schemas/User"}},
                },
                "UserListResponse": {
                    "type": "object",
                    "properties": {
                        "users": {"type": "array", "items": {"$ref": "#/components/schemas/User"}},
                        "total": {"type": "integer"},
                    },
                },
                "RegisterRequest": {
                    "type": "object",
                    "required": ["full_name", "email", "password"],
                    "properties": {
                        "full_name": {"type": "string", "minLength": 2, "maxLength": 100},
                        "email": {"type": "string", "format": "email"},
                        "password": {"type": "string", "minLength": 6, "maxLength": 128},
                        "bac_series": {"type": "string", "maxLength": 40},
                    },
                },
                "LoginRequest": {
                    "type": "object",
                    "required": ["email", "password"],
                    "properties": {
                        "email": {"type": "string", "format": "email"},
                        "password": {"type": "string"},
                    },
                },
                "AuthResponse": {
                    "type": "object",
                    "properties": {
                        "user": {"$ref": "#/components/schemas/User"},
                        "token": {"type": "string"},
                    },
                },
                "UpdateProfileRequest": {
                    "type": "object",
                    "properties": {
                        "full_name": {"type": "string"},
                        "bac_series": {"type": "string"},
                        "current_password": {"type": "string"},
                        "new_password": {"type": "string", "minLength": 6},
                    },
                },
                "AdminCreateUserRequest": {
                    "type": "object",
                    "required": ["full_name", "email", "password"],
                    "properties": {
                        "full_name": {"type": "string"},
                        "email": {"type": "string", "format": "email"},
                        "password": {"type": "string", "minLength": 6},
                        "role": {"type": "string", "enum": ["user", "admin"], "default": "user"},
                        "bac_series": {"type": "string"},
                        "is_active": {"type": "boolean", "default": True},
                    },
                },
                "AdminUpdateUserRequest": {
                    "type": "object",
                    "properties": {
                        "full_name": {"type": "string"},
                        "email": {"type": "string", "format": "email"},
                        "role": {"type": "string", "enum": ["user", "admin"]},
                        "is_active": {"type": "boolean"},
                        "bac_series": {"type": "string"},
                        "password": {"type": "string", "minLength": 6},
                    },
                },
                "ConversationSummary": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "user_id": {"type": "string"},
                        "title": {"type": "string"},
                        "message_count": {"type": "integer"},
                        "last_message_preview": {"type": "string"},
                        "created_at": {"type": "string", "format": "date-time"},
                        "updated_at": {"type": "string", "format": "date-time"},
                    },
                },
                "ConversationMessage": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "conversation_id": {"type": "string"},
                        "role": {"type": "string", "enum": ["user", "assistant"]},
                        "content": {"type": "string"},
                        "sources": {"type": "array", "items": {"$ref": "#/components/schemas/ChatSource"}},
                        "provider": {"type": "string"},
                        "created_at": {"type": "string", "format": "date-time"},
                    },
                },
                "ConversationListResponse": {
                    "type": "object",
                    "properties": {
                        "conversations": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/ConversationSummary"},
                        },
                        "total": {"type": "integer"},
                    },
                },
                "ConversationEnvelope": {
                    "type": "object",
                    "properties": {"conversation": {"$ref": "#/components/schemas/ConversationSummary"}},
                },
                "ConversationDetailEnvelope": {
                    "type": "object",
                    "properties": {
                        "conversation": {
                            "allOf": [
                                {"$ref": "#/components/schemas/ConversationSummary"},
                                {
                                    "type": "object",
                                    "properties": {
                                        "messages": {
                                            "type": "array",
                                            "items": {"$ref": "#/components/schemas/ConversationMessage"},
                                        }
                                    },
                                },
                            ]
                        }
                    },
                },
                "HealthResponse": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "example": "ok"},
                        "llm_provider": {"type": "string"},
                        "llm_model": {"type": "string"},
                        "chromadb_active": {"type": "boolean"},
                        "vector_count": {"type": "integer"},
                        "embedding_backend": {"type": "string"},
                        "total_ipes": {"type": "integer"},
                        "total_chunks": {"type": "integer"},
                        "total_users": {"type": "integer"},
                    },
                },
                "MetadataResponse": {
                    "type": "object",
                    "properties": {
                        "llm_provider": {"type": "string"},
                        "llm_model": {"type": "string"},
                        "chromadb_active": {"type": "boolean"},
                        "total_ipes": {"type": "integer"},
                        "total_filieres": {"type": "integer"},
                        "total_specialites_uniques": {"type": "integer"},
                        "regions": {"type": "array", "items": {"type": "string"}},
                        "villes_par_region": {
                            "type": "object",
                            "additionalProperties": {"type": "array", "items": {"type": "string"}},
                        },
                        "villes_principales": {"type": "array", "items": {"type": "string"}},
                        "diplomes": {"type": "array", "items": {"type": "string"}},
                        "domaines": {"type": "array", "items": {"type": "string"}},
                        "langues": {"type": "array", "items": {"type": "string"}},
                    },
                },
                "ChatFilters": {
                    "type": "object",
                    "properties": {
                        "region": {"type": "string"},
                        "ville": {"type": "string"},
                        "diplome": {"type": "string"},
                        "langue": {"type": "string", "enum": ["français", "anglais", "bilingue"]},
                    },
                },
                "ChatRequest": {
                    "type": "object",
                    "required": ["message"],
                    "properties": {
                        "message": {"type": "string", "minLength": 1, "maxLength": 2000},
                        "conversation_id": {"type": "string", "description": "ID d'une conversation sauvegardée (utilisateur connecté)"},
                        "session_id": {"type": "string", "maxLength": 128},
                        "filters": {"$ref": "#/components/schemas/ChatFilters"},
                    },
                },
                "ChatSource": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string"},
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "subtitle": {"type": "string"},
                    },
                },
                "ChatResponse": {
                    "type": "object",
                    "properties": {
                        "session_id": {"type": "string"},
                        "conversation_id": {"type": "string"},
                        "conversation_title": {"type": "string"},
                        "provider": {"type": "string"},
                        "reply": {"type": "string"},
                        "tools_used": {"type": "array", "items": {"type": "object"}},
                        "sources": {"type": "array", "items": {"$ref": "#/components/schemas/ChatSource"}},
                    },
                },
                "ChatResetRequest": {
                    "type": "object",
                    "properties": {"session_id": {"type": "string"}},
                },
                "ChatResetResponse": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string"},
                        "session_id": {"type": "string", "nullable": True},
                    },
                },
                "IpesSummary": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "denomination": {"type": "string"},
                        "sigle": {"type": "string"},
                        "region": {"type": "string"},
                        "ville": {"type": "string"},
                        "quartier_adresse": {"type": "string"},
                        "diplomes_offerts": {"type": "array", "items": {"type": "string"}},
                        "langues": {"type": "array", "items": {"type": "string"}},
                        "domaines": {"type": "array", "items": {"type": "string"}},
                        "telephones": {"type": "array", "items": {"type": "string"}},
                        "pages_source": {"type": "array", "items": {"type": "integer"}},
                    },
                },
                "SearchResponse": {
                    "type": "object",
                    "properties": {
                        "ipes": {"type": "object"},
                        "passages_rag": {"type": "object"},
                    },
                },
                "IpesDetail": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "denomination": {"type": "string"},
                        "sigle": {"type": "string"},
                        "region": {"type": "string"},
                        "ville": {"type": "string"},
                        "quartier_adresse": {"type": "string"},
                        "promoteur": {"type": "string"},
                        "contacts": {"type": "object"},
                        "references_administratives": {"type": "object"},
                        "langues": {"type": "array", "items": {"type": "string"}},
                        "diplomes_offerts": {"type": "array", "items": {"type": "string"}},
                        "domaines": {"type": "array", "items": {"type": "string"}},
                        "tutelles_academiques": {"type": "array", "items": {"type": "string"}},
                        "pages_source": {"type": "array", "items": {"type": "integer"}},
                        "formations": {"type": "array", "items": {"type": "object"}},
                    },
                },
                "ErrorResponse": {
                    "type": "object",
                    "properties": {"error": {"type": "string"}},
                },
            },
        },
    }
