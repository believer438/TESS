# NotificationWorker skeleton

Job `notification.v1`, retry borné et DLQ. La création in-app est idempotente
par couple utilisateur/événement source : un rejeu conserve l'identifiant et
l'état lu/archivé de la notification existante.
