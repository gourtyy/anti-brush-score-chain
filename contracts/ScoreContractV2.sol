// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title ScoreContractV2
/// @notice 网络小说平台反刷分合约：链下网号锚定 + 链上 nullifier 去重 + 签名身份绑定
/// @dev 设计要点：
///      1) 身份锚定在链下完成（网号核验），链上只存 anchorHash，不存任何明文身份信息；
///      2) register 由身份自己的地址发起，把「地址」与「网号身份」一次性焊死；
///      3) submitScore 不收 nullifier 参数，由合约内部计算，从接口层面消除伪造入口；
///      4) 签名绑定 chainId 与合约地址，避免跨链、跨合约重放。
contract ScoreContractV2 {
    /// @notice secp256k1 曲线阶的一半，用于拒绝可延展签名（s 过大）
    uint256 private constant SECP256K1N_HALF =
        0x7FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF5D576E7357A4501DDFE92F46681B20A0;

    /// @notice EIP-191 前缀，使签名可被 MetaMask / eth_account 等标准工具生成
    bytes private constant EIP191_PREFIX = "\x19Ethereum Signed Message:\n32";

    /// @notice 网号锚定哈希 => 绑定的地址（address(0) 表示未注册）
    mapping(bytes32 => address) public anchors;

    /// @notice 地址 => 网号锚定哈希（bytes32(0) 表示未注册）
    mapping(address => bytes32) public anchorOf;

    /// @notice nullifier => 是否已用过（一人一书只允许一次）
    mapping(bytes32 => bool) public usedNullifiers;

    /// @notice nullifier => 分数
    mapping(bytes32 => uint8) public scores;

    /// @notice 书籍 => 有效评分数
    mapping(bytes32 => uint32) public bookCount;

    /// @notice 书籍 => 分数总和（截尾平均等复杂统计放在链下按事件计算）
    mapping(bytes32 => uint256) public bookSum;

    event IdentityAnchored(
        bytes32 indexed anchorHash,
        bytes32 indexed commitment,
        address indexed owner
    );

    event ScoreSubmitted(
        bytes32 indexed nullifier,
        bytes32 indexed bookId,
        bytes32 indexed anchorHash,
        uint8 score
    );

    /// @notice 注册身份锚定：一个网号只能绑一个地址，一个地址也只能绑一个网号
    /// @param anchorHash keccak256(网号 + 平台盐)，由链下锚定服务生成
    /// @param commitment keccak256(地址 + anchorHash)，必须由调用者地址算出
    function register(bytes32 anchorHash, bytes32 commitment) external {
        require(anchorHash != bytes32(0), "anchorHash cannot be zero");
        require(commitment != bytes32(0), "commitment cannot be zero");
        require(anchors[anchorHash] == address(0), "anchor already registered");
        require(anchorOf[msg.sender] == bytes32(0), "address already anchored");
        require(
            commitment == keccak256(abi.encodePacked(msg.sender, anchorHash)),
            "commitment mismatch"
        );

        anchors[anchorHash] = msg.sender;
        anchorOf[msg.sender] = anchorHash;

        emit IdentityAnchored(anchorHash, commitment, msg.sender);
    }

    /// @notice 提交评分。任何人都可以转发这笔交易，但签名者必须是被锚定的身份本人
    /// @param anchorHash 身份锚定哈希
    /// @param bookId keccak256(书籍业务 ID)
    /// @param score 1-10
    /// @param signature 对 scoreDigest(...) 的 65 字节 EIP-191 签名
    /// @return nullifier 本次投票的票据编号，由合约算出
    function submitScore(
        bytes32 anchorHash,
        bytes32 bookId,
        uint8 score,
        bytes calldata signature
    ) external returns (bytes32 nullifier) {
        address owner = anchors[anchorHash];
        require(owner != address(0), "identity not anchored");
        require(score >= 1 && score <= 10, "score must be 1-10");

        nullifier = computeNullifier(anchorHash, bookId);
        require(!usedNullifiers[nullifier], "nullifier already used");

        require(
            _recover(scoreDigest(anchorHash, bookId, score), signature) == owner,
            "signature mismatch"
        );

        usedNullifiers[nullifier] = true;
        scores[nullifier] = score;
        bookCount[bookId] += 1;
        bookSum[bookId] += score;

        emit ScoreSubmitted(nullifier, bookId, anchorHash, score);
    }

    /// @notice 计算票据编号：同一身份 + 同一本书恒定，跨书不同
    function computeNullifier(bytes32 anchorHash, bytes32 bookId) public pure returns (bytes32) {
        return keccak256(abi.encodePacked(anchorHash, bookId));
    }

    /// @notice 计算待签名摘要，链下签名时必须使用此值
    /// @dev 内含 address(this) 与 chainId，换链或换合约地址都会失效
    function scoreDigest(
        bytes32 anchorHash,
        bytes32 bookId,
        uint8 score
    ) public view returns (bytes32) {
        bytes32 inner = keccak256(
            abi.encode(address(this), block.chainid, anchorHash, bookId, score)
        );
        return keccak256(abi.encodePacked(EIP191_PREFIX, inner));
    }

    /// @notice 查询某票据的分数
    function getScore(bytes32 nullifier) external view returns (uint8) {
        return scores[nullifier];
    }

    /// @notice 查询某本书的有效评分笔数与总分
    function getBookStat(bytes32 bookId) external view returns (uint32 count, uint256 sum) {
        return (bookCount[bookId], bookSum[bookId]);
    }

    /// @dev 从 65 字节签名中还原签名者，并做基础合法性校验
    function _recover(bytes32 digest, bytes calldata signature) private pure returns (address) {
        require(signature.length == 65, "signature must be 65 bytes");

        bytes32 r;
        bytes32 s;
        uint8 v;
        assembly {
            r := calldataload(signature.offset)
            s := calldataload(add(signature.offset, 32))
            v := byte(0, calldataload(add(signature.offset, 64)))
        }

        if (v < 27) {
            v += 27;
        }
        require(v == 27 || v == 28, "invalid signature v");
        require(uint256(s) <= SECP256K1N_HALF, "invalid signature s");

        address signer = ecrecover(digest, v, r, s);
        require(signer != address(0), "invalid signature");
        return signer;
    }
}
