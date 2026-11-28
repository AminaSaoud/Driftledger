// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title DriftLedger : journal d'audit d'un apprentissage fédéré.
/// @notice Un contrat est déployé par run. Seul le serveur FL (le compte qui
/// a déployé le contrat) peut écrire. Pour chaque round, on enregistre la
/// mise à jour de chaque client (hash du modèle local, CID IPFS, performances,
/// drift, décision du serveur, signature du client), puis le hash et le CID du
/// modèle global agrégé.
///
/// Identité (niveau 2) : chaque organisation a sa propre clé. Le serveur
/// enregistre l'adresse de chaque client (registerClients). À chaque round, le
/// client signe clientDigest(round, clientId, modelHash) ; le contrat retrouve
/// le signataire avec ecrecover. Une signature invalide n'annule pas la
/// transaction : elle est enregistrée comme telle (signatureValid = false),
/// ce qui laisse une trace d'audit de la tentative.
///
/// Les performances sont en points de base (accuracy 0.7312 -> 7312).
contract DriftLedger {
    enum Decision { Kept, Excluded, Downweighted }

    struct ClientRecord {
        bytes32 clientId;      // pseudonyme : sha256(sel:cid)
        bytes32 modelHash;     // sha256 des poids, tel que signé par le client
        uint16 accBefore;      // modèle global sur la validation locale
        uint16 accAfter;       // après entraînement local
        uint16 f1After;
        bool driftDetected;
        uint8 decision;        // Decision
        string ipfsCid;        // CID IPFS du modèle local (vide si IPFS désactivé)
        bytes signature;       // signature du client (65 octets r,s,v), vide si absente
    }

    address public immutable server;
    uint32 public lastCommittedRound;

    mapping(bytes32 => address) public clientAddressOf;                 // clientId -> adresse
    mapping(uint32 => bytes32) public globalModelOf;                    // round -> hash global
    mapping(uint32 => string) public globalModelCidOf;                  // round -> CID global
    mapping(uint32 => mapping(bytes32 => bytes32)) public localModelOf; // round -> client -> hash
    mapping(uint32 => mapping(bytes32 => bool)) public signatureValidOf;
    mapping(uint32 => bool) public committed;
    mapping(uint32 => uint8) public clientCount;

    event ClientRegistered(bytes32 indexed clientId, address account);
    event ClientRevoked(bytes32 indexed clientId, address previousAccount);
    event ClientUpdate(
        uint32 indexed round,
        bytes32 indexed clientId,
        bytes32 modelHash,
        uint16 accBefore,
        uint16 accAfter,
        uint16 f1After,
        bool driftDetected,
        uint8 decision,
        string ipfsCid,
        bool signatureValid
    );
    event RoundCommitted(
        uint32 indexed round, bytes32 globalModelHash, uint8 nClients, uint8 nKept,
        string globalModelCid
    );

    error NotServer();
    error RoundAlreadyCommitted(uint32 round);
    error DuplicateClient(uint32 round, bytes32 clientId);
    error InvalidRecord();

    modifier onlyServer() {
        if (msg.sender != server) revert NotServer();
        _;
    }

    constructor() {
        server = msg.sender;
    }

    /// @notice Enregistre (ou remplace) l'adresse de chaque client.
    function registerClients(bytes32[] calldata ids, address[] calldata accounts) external onlyServer {
        if (ids.length != accounts.length) revert InvalidRecord();
        for (uint256 i = 0; i < ids.length; i++) {
            if (ids[i] == bytes32(0) || accounts[i] == address(0)) revert InvalidRecord();
            clientAddressOf[ids[i]] = accounts[i];
            emit ClientRegistered(ids[i], accounts[i]);
        }
    }

    /// @notice Révoque un client : son adresse est effacée, ses signatures
    /// suivantes seront enregistrées comme invalides. Réinscription possible
    /// avec registerClients.
    function revokeClient(bytes32 clientId) external onlyServer {
        address previous = clientAddressOf[clientId];
        if (previous == address(0)) revert InvalidRecord();
        delete clientAddressOf[clientId];
        emit ClientRevoked(clientId, previous);
    }

    /// @notice Message que le client signe pour un round (lié à ce contrat et à cette chaîne).
    function clientDigest(uint32 round, bytes32 clientId, bytes32 modelHash) public view returns (bytes32) {
        return keccak256(abi.encode(block.chainid, address(this), round, clientId, modelHash));
    }

    /// @notice Adresse qui a signé (zéro si la signature est mal formée).
    function recoverSigner(uint32 round, bytes32 clientId, bytes32 modelHash, bytes calldata signature)
        public view returns (address)
    {
        if (signature.length != 65) return address(0);
        bytes32 r = bytes32(signature[0:32]);
        bytes32 s = bytes32(signature[32:64]);
        uint8 v = uint8(signature[64]);
        if (v < 27) v += 27;
        // Rejette les signatures malléables (s dans la moitié haute de la courbe).
        if (uint256(s) > 0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0) {
            return address(0);
        }
        bytes32 ethHash = keccak256(abi.encodePacked(
            "\x19Ethereum Signed Message:\n32", clientDigest(round, clientId, modelHash)
        ));
        return ecrecover(ethHash, v, r, s);
    }

    /// @notice Mode « per_client » : une transaction par client.
    function recordClientUpdate(uint32 round, ClientRecord calldata r) external onlyServer {
        _record(round, r);
    }

    /// @notice Clôture du round : hash (et CID) du modèle global obtenu après agrégation.
    function commitRound(uint32 round, bytes32 globalModelHash, uint8 nKept, string calldata globalModelCid)
        external onlyServer
    {
        _commit(round, globalModelHash, nKept, globalModelCid);
    }

    /// @notice Mode « batch » : tous les clients + clôture en une seule transaction.
    function recordRound(
        uint32 round,
        ClientRecord[] calldata records,
        bytes32 globalModelHash,
        uint8 nKept,
        string calldata globalModelCid
    ) external onlyServer {
        for (uint256 i = 0; i < records.length; i++) {
            _record(round, records[i]);
        }
        _commit(round, globalModelHash, nKept, globalModelCid);
    }

    /// @notice Le hash fourni est-il bien celui du modèle global du round ?
    function verifyGlobal(uint32 round, bytes32 modelHash) external view returns (bool) {
        return committed[round] && globalModelOf[round] == modelHash;
    }

    /// @notice Le hash fourni est-il bien celui du modèle local du client à ce round ?
    function verifyLocal(uint32 round, bytes32 clientId, bytes32 modelHash) external view returns (bool) {
        bytes32 h = localModelOf[round][clientId];
        return h != bytes32(0) && h == modelHash;
    }

    function _record(uint32 round, ClientRecord calldata r) internal {
        if (committed[round]) revert RoundAlreadyCommitted(round);
        if (r.clientId == bytes32(0) || r.modelHash == bytes32(0)) revert InvalidRecord();
        if (r.decision > uint8(Decision.Downweighted)) revert InvalidRecord();
        if (r.accBefore > 10000 || r.accAfter > 10000 || r.f1After > 10000) revert InvalidRecord();
        if (localModelOf[round][r.clientId] != bytes32(0)) revert DuplicateClient(round, r.clientId);

        address expected = clientAddressOf[r.clientId];
        bool sigOk = expected != address(0)
            && recoverSigner(round, r.clientId, r.modelHash, r.signature) == expected;

        localModelOf[round][r.clientId] = r.modelHash;
        signatureValidOf[round][r.clientId] = sigOk;
        clientCount[round] += 1;
        _emitUpdate(round, r, sigOk);
    }

    function _emitUpdate(uint32 round, ClientRecord calldata r, bool sigOk) internal {
        emit ClientUpdate(
            round, r.clientId, r.modelHash, r.accBefore, r.accAfter, r.f1After,
            r.driftDetected, r.decision, r.ipfsCid, sigOk
        );
    }

    function _commit(uint32 round, bytes32 globalModelHash, uint8 nKept, string calldata cid) internal {
        if (committed[round]) revert RoundAlreadyCommitted(round);
        if (globalModelHash == bytes32(0)) revert InvalidRecord();
        committed[round] = true;
        globalModelOf[round] = globalModelHash;
        globalModelCidOf[round] = cid;
        if (round > lastCommittedRound) lastCommittedRound = round;
        emit RoundCommitted(round, globalModelHash, clientCount[round], nKept, cid);
    }
}
